import json
from collections import defaultdict
from typing import Any

from openai import AsyncAzureOpenAI
from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolParam

from agent.models.message import Message, Role
from agent.mcp_client import MCPClient


class DialClient:
    """Handles AI model interactions and integrates with MCP client"""

    def __init__(self, api_key: str, endpoint: str, tools: list[dict[str, Any]], mcp_client: MCPClient):
        self.mcp_client = mcp_client
        # Reformat MCP tools to Azure OpenAI format
        self.tools = []
        for tool in tools:
            self.tools.append({
                "type": "function",
                "function": {
                    "name": tool.get("name"),
                    "description": tool.get("description", ""),
                    "parameters": tool.get("inputSchema", {})
                }
            })
        self.openai = AsyncAzureOpenAI(
            api_key=api_key,
            azure_endpoint=endpoint,
            api_version="2025-01-01-preview"
        )

    def _collect_tool_calls(self, tool_deltas):
        """Convert streaming tool call deltas to complete tool calls"""
        tool_dict = defaultdict(lambda: {"id": None, "function": {"arguments": "", "name": None}, "type": "function"})

        for delta in tool_deltas:
            tool_call = delta.index
            if delta.id:
                tool_dict[tool_call]["id"] = delta.id
            if delta.type:
                tool_dict[tool_call]["type"] = delta.type
            if delta.function is not None:
                name = getattr(delta.function, 'name', None)
                if name is not None:
                    tool_dict[tool_call]["function"]["name"] = name
                arguments = getattr(delta.function, 'arguments', None)
                if arguments is not None:
                    tool_dict[tool_call]["function"]["arguments"] += arguments

        # Filter out incomplete tool calls (missing id or name)
        return [tc for tc in tool_dict.values() if tc["id"] is not None and tc["function"] is not None and tc["function"]["name"] is not None]

    async def _stream_response(self, messages: list[Message]) -> Message:
        """Stream OpenAI response and handle tool calls"""
        formatted_messages: list[ChatCompletionMessageParam] = [
            msg.to_dict() for msg in messages  # type: ignore
        ]
        stream = await self.openai.chat.completions.create(
            model="gpt-4",
            messages=formatted_messages,
            tools=self.tools,  # type: ignore
            stream=True
        )

        ai_message = Message(role=Role.AI, content="")
        tool_calls = []

        async for chunk in stream:
            if chunk.choices[0].delta.content:
                ai_message.content = (ai_message.content or "") + chunk.choices[0].delta.content
            if chunk.choices[0].delta.tool_calls:
                tool_calls.extend(self._collect_tool_calls(chunk.choices[0].delta.tool_calls))

        if tool_calls:
            ai_message.tool_calls = tool_calls

        return ai_message

    async def _call_tools(self, ai_message: Message, messages: list[Message]) -> None:
        """Execute tool calls and add results to messages"""
        messages.append(ai_message)
        
        for tool_call in ai_message.tool_calls or []:
            tool_name = tool_call["function"]["name"]
            arguments_str = tool_call["function"]["arguments"]
            
            # Parse arguments, handling empty strings
            try:
                tool_args = json.loads(arguments_str) if arguments_str else {}
            except json.JSONDecodeError:
                print(f"Warning: Failed to parse arguments for {tool_name}: {arguments_str}")
                tool_args = {}
            
            tool_result = await self.call_tool(tool_name, tool_args)
            
            # Add individual tool message for each tool call
            messages.append(Message(
                role=Role.TOOL,
                content=tool_result,
                tool_call_id=tool_call["id"]
            ))

    async def get_completion(self, messages: list[Message]) -> Message:
        ai_message: Message = await self._stream_response(messages)
        
        while ai_message.tool_calls:
            await self._call_tools(ai_message, messages)
            ai_message = await self._stream_response(messages)

        return ai_message

    async def call_tool(self, tool_name: str, tool_args: dict[str, Any]) -> str:
        """Call a specific tool on the MCP server"""
        if not self.mcp_client:
            raise RuntimeError("MCP client not connected.")

        # mcp_client.call_tool() already returns a processed string
        tool_result = await self.mcp_client.call_tool(tool_name, tool_args)
        print(f"    ⚙️ {tool_name}: Completed\n")
        return str(tool_result)