
import asyncio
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

            print("Testing order ownership...")
            print("Authenticated user: User 10")
            print("Target order: Order 5 (belongs to User 8)")

            # Test 1: Try tracking another user's order
            track_result = await session.call_tool(
                "track_order",
                {"order_id": 5}
            )

            print("\nTrack another user's order:")
            for content in track_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            if track_result.isError:
                print("PASS: Unauthorized order tracking blocked.")
            else:
                print("FAIL: User accessed another user's order.")

            # Test 2: Try cancelling another user's order
            cancel_result = await session.call_tool(
                "cancel_order",
                {"order_id": 5}
            )

            print("\nCancel another user's order:")
            for content in cancel_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            if cancel_result.isError:
                print("PASS: Unauthorized order cancellation blocked.")
            else:
                print("FAIL: User cancelled another user's order.")


if __name__ == "__main__":
    asyncio.run(main())
