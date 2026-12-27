
import asyncio
import os
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


ROOT_DIR = Path(__file__).resolve().parent.parent
TOKEN_FILE = ROOT_DIR / "evaluation" / "eval_token.txt"

MCP_URL = "http://127.0.0.1:8002/mcp"


async def main():
    token = TOKEN_FILE.read_text(
        encoding="utf-8"
    ).strip()

    if not token:
        raise ValueError("Evaluation token is empty.")

    headers = {
        "Authorization": f"Bearer {token}"
    }

    async with streamablehttp_client(
        MCP_URL,
        headers=headers,
    ) as (read_stream, write_stream, get_session_id):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            await session.initialize()

            tools = await session.list_tools()

            print("MCP connection successful.")

            print(
                "Discovered tools:",
                sorted(tool.name for tool in tools.tools),
            )

            profile = await session.call_tool(
                "get_my_profile",
                {},
            )

            print("\nProfile response:")
            print(profile.content)


if __name__ == "__main__":
    asyncio.run(main())
