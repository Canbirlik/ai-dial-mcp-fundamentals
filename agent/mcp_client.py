import json
from typing import Optional, Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent, GetPromptResult, ReadResourceResult, Resource, TextResourceContents, BlobResourceContents, Prompt
from pydantic import AnyUrl


class MCPClient:
    """Handles MCP server connection and tool execution"""

    def __init__(self, mcp_server_url: str) -> None:
        self.mcp_server_url = mcp_server_url
        self.session: Optional[ClientSession] = None
        self._streams_context = None
        self._session_context = None

    async def __aenter__(self):
        self._streams_context = streamable_http_client(self.mcp_server_url)
        read_stream, write_stream, _ = await self._streams_context.__aenter__()
        self._session_context = ClientSession(read_stream, write_stream)
        self.session = await self._session_context.__aenter__()
        result = await self.session.initialize()
        print(result)
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session and self._session_context:
            await self._session_context.__aexit__(exc_type, exc_val, exc_tb)
        if self._streams_context:
            await self._streams_context.__aexit__(exc_type, exc_val, exc_tb)

    async def get_tools(self) -> list[dict[str, Any]]:
        """Get available tools from MCP server"""
        if not self.session:
            raise RuntimeError("MCP client not connected. Call connect() first.")
        tools = await self.session.list_tools()
        return [tool.model_dump() for tool in tools.tools]

    def _extract_essential_fields(self, text: str) -> str:
        """Extract only essential user fields from tool results"""
        try:
            # Try to parse as JSON array of users
            data = json.loads(text)
            if isinstance(data, list):
                simplified = []
                for user in data:
                    if isinstance(user, dict):
                        simplified.append({
                            "id": user.get("id"),
                            "name": user.get("name"),
                            "surname": user.get("surname"),
                            "email": user.get("email"),
                            "gender": user.get("gender"),
                            "city": user.get("address", {}).get("city") if isinstance(user.get("address"), dict) else None
                        })
                return json.dumps(simplified)
        except json.JSONDecodeError:
            pass
        
        # If it's markdown formatted, extract just the summary lines
        if "```" in text:
            lines = text.split("\n")
            essential_lines = []
            for line in lines:
                if any(field in line for field in ["id:", "name:", "surname:", "email:", "gender:"]):
                    essential_lines.append(line)
            if essential_lines:
                return "```\n" + "\n".join(essential_lines) + "\n```"
        
        return text

    async def call_tool(self, tool_name: str, tool_args: dict[str, Any]) -> Any:
        """Call a specific tool on the MCP server"""
        if not self.session:
            raise RuntimeError("MCP client not connected. Call connect() first.")

        tool_result: CallToolResult = await self.session.call_tool(tool_name, tool_args)
        content = tool_result.content[0]
        if isinstance(content, TextContent):
            result_text = content.text
            # Extract essential fields for search results
            if tool_name in ["search_user", "get_user_by_id"]:
                result_text = self._extract_essential_fields(result_text)
            return result_text
        else:
            return content

    async def get_resources(self) -> list[Resource]:
        """Get available resources from MCP server"""
        if not self.session:
            raise RuntimeError("MCP client not connected.")
        try:
            resources_result = await self.session.list_resources()
            return resources_result.resources
        except Exception as e:
            print(f"Error getting resources: {e}")
            return []

    async def get_resource(self, uri: AnyUrl) -> str:
        """Get specific resource content"""
        if not self.session:
            raise RuntimeError("MCP client not connected.")

        resource_result: ReadResourceResult = await self.session.read_resource(uri)
        content = resource_result.contents[0]
        if isinstance(content, TextResourceContents):
            return content.text
        elif isinstance(content, BlobResourceContents):
            return content.blob
        return ""

    async def get_prompts(self) -> list[Prompt]:
        """Get available prompts from MCP server"""
        if not self.session:
            raise RuntimeError("MCP client not connected.")
        try:
            prompts_result = await self.session.list_prompts()
            return prompts_result.prompts
        except Exception as e:
            print(f"Error getting prompts: {e}")
            return []

    async def get_prompt(self, name: str) -> str:
        """Get specific prompt content"""
        if not self.session:
            raise RuntimeError("MCP client not connected.")
        prompt_result: GetPromptResult = await self.session.get_prompt(name)
        combined_content = ""
        for message in prompt_result.messages:
            if hasattr(message, 'content'):
                if isinstance(message.content, TextContent):
                    combined_content += message.content.text + "\n"
                elif isinstance(message.content, str):
                    combined_content += message.content + "\n"
        return combined_content