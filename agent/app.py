import asyncio
import json
import os

from mcp import Resource
from mcp.types import Prompt

from agent.mcp_client import MCPClient
from agent.dial_client import DialClient
from agent.models.message import Message, Role
from agent.prompts import SYSTEM_PROMPT


# https://remote.mcpservers.org/fetch/mcp
# Pay attention that `fetch` doesn't have resources and prompts

async def main():
    # 1. Create MCP client and open connection to the MCP server (use `async with {YOUR_MCP_CLIENT} as mcp_client`),
    #    mcp_server_url="http://localhost:8005/mcp"
    async with MCPClient(mcp_server_url="http://localhost:8005/mcp") as mcp_client:
        # 2. Get Available MCP Resources and print them
        resources = await mcp_client.get_resources()
        print("Available MCP Resources:")
        for resource in resources:
            print(f"  - {resource.name}: {resource.uri}")
        
        # 3. Get Available MCP Tools, assign to `tools` variable, print tool as well
        tools = await mcp_client.get_tools()
        print("Available MCP Tools:")
        for tool in tools:
            print(f"  - {tool['name']}")
        
        # 4. Create DialClient
        api_key = os.getenv("DIAL_API_KEY")
        endpoint = "https://ai-proxy.lab.epam.com"
        if not api_key or not endpoint:
            raise ValueError("DIAL_API_KEY and DIAL_ENDPOINT environment variables must be set")
        dial_client = DialClient(api_key=api_key, endpoint=endpoint, tools=tools, mcp_client=mcp_client)
        
        # 5. Create list with messages and add there SYSTEM_PROMPT with instructions to LLM
        messages = [Message(role=Role.SYSTEM, content=SYSTEM_PROMPT)]
        
        # 6. Add to messages Prompts from MCP server as User messages
        prompts = await mcp_client.get_prompts()
        for prompt in prompts:
            messages.append(Message(role=Role.USER, content=prompt.description or prompt.name))
        
        # 7. Create console chat (infinite loop + ability to exit from chat + preserve message history after the call to dial client)
        while True:
            user_input = input("You: ").strip()
            if user_input.lower() in ["exit", "quit", "bye"]:
                print("Goodbye!")
                break
            
            messages.append(Message(role=Role.USER, content=user_input))
            response = await dial_client.get_completion(messages)
            print(f"Assistant: {response.content}")
            messages.append(response)


if __name__ == "__main__":
    asyncio.run(main())
