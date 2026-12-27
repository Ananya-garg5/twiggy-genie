
import asyncio
import json
import os

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


load_dotenv()

MCP_SERVER_URL = "http://127.0.0.1:8001/mcp"
TOKEN = os.getenv("TWIGGY_TOKEN")


def print_result(result):
    for item in result.content:
        if hasattr(item, "text"):
            try:
                print(json.dumps(
                    json.loads(item.text),
                    indent=4
                ))
            except json.JSONDecodeError:
                print(item.text)


async def main():

    if not TOKEN:
        raise ValueError("TWIGGY_TOKEN is missing.")

    headers = {
        "Authorization": f"Bearer {TOKEN}"
    }

    async with streamablehttp_client(
        MCP_SERVER_URL,
        headers=headers
    ) as (read_stream, write_stream, _):

        async with ClientSession(
            read_stream,
            write_stream
        ) as session:

            await session.initialize()

            # Step 1: Add a test item
            print("\nAdding test dish D1804:")

            add_result = await session.call_tool(
                "add_to_cart",
                {
                    "dish_id": "D1804",
                    "quantity": 1
                }
            )

            print_result(add_result)

            if add_result.isError:
                print("Test stopped: Could not add test dish.")
                return

            # Step 2: Remove the same item
            print("\nRemoving test dish D1804:")

            remove_result = await session.call_tool(
                "remove_from_cart",
                {
                    "dish_id": "D1804"
                }
            )

            print_result(remove_result)

            if remove_result.isError:
                print("Removal failed.")
                return

            # Step 3: Verify cart
            print("\nCart after removal:")

            cart_result = await session.call_tool(
                "view_cart",
                {}
            )

            print_result(cart_result)


if __name__ == "__main__":
    asyncio.run(main())
