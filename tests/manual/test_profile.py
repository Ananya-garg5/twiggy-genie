
import asyncio
import json
import os

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    server_url = "http://127.0.0.1:8001/mcp"

    token = os.environ.get("TWIGGY_TOKEN")

    if not token:
        raise ValueError("TWIGGY_TOKEN is missing.")

    headers = {
        "Authorization": f"Bearer {token}"
    }

    async with streamablehttp_client(
        server_url,
        headers=headers,
    ) as (read_stream, write_stream, get_session_id):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            await session.initialize()

            # Check registered tools
            tools = await session.list_tools()

            print("Available MCP tools:")
            for tool in tools.tools:
                print("-", tool.name)

            # Fetch authenticated user's profile
            result = await session.call_tool(
                "get_my_profile",
                {},
            )

            print("\nProfile result:")

            for item in result.content:
                if hasattr(item, "text"):
                    print(json.dumps(
                        json.loads(item.text),
                        indent=4,
                    ))


if __name__ == "__main__":
    asyncio.run(main())
