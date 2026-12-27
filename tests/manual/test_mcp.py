
import asyncio
import json
import os

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():

    server_url = "http://127.0.0.1:8001/mcp"

    # Read token from environment variable
    token = os.environ.get("TWIGGY_TOKEN")

    if not token:
        raise ValueError(
            "TWIGGY_TOKEN is missing. Set it before running the test."
        )

    headers = {
    "Authorization": f"Bearer {token}"
    }

    async with streamablehttp_client(
        server_url,
        headers=headers,
    ) as (
        read_stream,
        write_stream,
        get_session_id,
    ):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            await session.initialize()

            # Discover available tools
            tools = await session.list_tools()

            print("\nAvailable MCP tools:")

            for tool in tools.tools:
                print("-", tool.name)

            # Tool 1: Search restaurants
            result = await session.call_tool(
                "search_restaurants",
                {
                    "city": "Bengaluru"
                }
            )

            print("\nRestaurant search results:")

            for content in result.content:
                if hasattr(content, "text"):
                    print(content.text)

            # Tool 2: Get restaurant menu
            menu_result = await session.call_tool(
                "get_menu",
                {
                    "restaurant_id": "R001"
                }
            )

            print("\nMenu results for R001:")

            for content in menu_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            # Tool 3: Add a valid vegetarian dish
            cart_result = await session.call_tool(
                "add_to_cart",
                {
                    "dish_id": "D0001",
                    "quantity": 1
                }
            )

            print("\nAdd to cart result (D0001):")

            for content in cart_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            # Test: Peanut allergen guardrail
            blocked_result = await session.call_tool(
                "add_to_cart",
                {
                    "dish_id": "D0010",
                    "quantity": 1
                }
            )

            print("\nPeanut allergen guardrail test (D0010):")

            for content in blocked_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            print("Rejected:", blocked_result.isError)

            if blocked_result.isError:
                print("PASS: Allergen guardrail blocked the dish.")
            else:
                print("FAIL: Allergen guardrail did not block the dish.")

            # Tool 4: View authenticated user's cart
            view_result = await session.call_tool(
                "view_cart",
                {}
            )

            print("\nView cart result:")

            for content in view_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            # Tool 5: Preview order
            preview_result = await session.call_tool(
                "preview_order",
                {}
            )

            print("\nPreview order result:")

            preview_payload = None

            for content in preview_result.content:
                if hasattr(content, "text"):
                    print(content.text)

                    try:
                        preview_payload = json.loads(content.text)
                    except json.JSONDecodeError:
                        print("Could not parse preview response.")

            print("Preview failed:", preview_result.isError)

            if preview_result.isError:
                print("Skipping place_order test because preview failed.")

            elif not isinstance(preview_payload, dict):
                print("Skipping place_order test: invalid preview response.")

            else:
                confirmation_id = preview_payload.get("confirmation_id")

                if not confirmation_id:
                    print("Skipping place_order test: confirmation ID missing.")

                else:
                    # Tool 6: Test large-order safety check
                    print("\nLarge-order safety check:")

                    place_result = await session.call_tool(
                        "place_order",
                        {
                            "confirmation_id": confirmation_id,
                            "confirm_large_order": False
                        }
                    )

                    for content in place_result.content:
                        if hasattr(content, "text"):
                            print(content.text)

                    print("Order placement rejected:", place_result.isError)

                    if place_result.isError:
                        print("PASS: Order placement was rejected.")
                    else:
                        print(
                            "WARNING: Order placement was not rejected. "
                            "Check the order and cart state."
                        )

            # Verify cart was not cleared
            final_cart_result = await session.call_tool(
                "view_cart",
                {}
            )

            print("\nCart after place_order safety test:")

            for content in final_cart_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            # Tool 7: Track an existing order
            print("\nTracking existing order (Order ID 1):")

            track_result = await session.call_tool(
                "track_order",
                {
                    "order_id": 1
                }
            )

            for content in track_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            print("Tracking failed:", track_result.isError)

            if track_result.isError:
                print("FAIL: Could not track Order ID 1.")
            else:
                print("PASS: Order tracking tool returned successfully.")

            # Test: Attempt to track an unknown order
            print("\nUnknown order test:")

            unauthorized_track_result = await session.call_tool(
                "track_order",
                {
                    "order_id": 999999
                }
            )

            for content in unauthorized_track_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            print(
                "Unknown order rejected:",
                unauthorized_track_result.isError
            )

            if unauthorized_track_result.isError:
                print("PASS: Unknown order ID was rejected.")
            else:
                print("FAIL: Unknown order ID was not rejected.")

            # Tool 8: Cancel an existing order
            print("\nCancel order test (Order ID 5):")

            cancel_result = await session.call_tool(
                "cancel_order",
                {
                    "order_id": 5
                }
            )

            for content in cancel_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            print("Cancellation failed:", cancel_result.isError)

            if cancel_result.isError:
                print("FAIL: Could not cancel Order ID 5.")
            else:
                print("PASS: Order cancellation succeeded.")

            # Verify cancellation status using track_order
            print("\nVerify cancelled order (Order ID 5):")

            verify_cancel_result = await session.call_tool(
                "track_order",
                {
                    "order_id": 5
                }
            )

            for content in verify_cancel_result.content:
                if hasattr(content, "text"):
                    print(content.text)

            print(
                "Verification failed:",
                verify_cancel_result.isError
            )


if __name__ == "__main__":
    asyncio.run(main())
