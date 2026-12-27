
import asyncio
import unittest

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


SERVER_URL = "http://127.0.0.1:8001/mcp"


async def call_mcp_tool(tool_name, arguments=None, token=None):
    headers = {}

    if token is not None:
        headers["Authorization"] = f"Bearer {token}"

    async with streamablehttp_client(
        SERVER_URL,
        headers=headers,
    ) as (read_stream, write_stream, get_session_id):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            await session.initialize()

            return await session.call_tool(
                tool_name,
                arguments or {},
            )


class MCPSecurityTests(unittest.TestCase):

    def test_missing_token_is_rejected(self):
        result = asyncio.run(
            call_mcp_tool(
                "get_my_profile",
                token=None,
            )
        )

        self.assertTrue(result.isError)

    def test_invalid_token_is_rejected(self):
        result = asyncio.run(
            call_mcp_tool(
                "get_my_profile",
                token="invalid-test-token",
            )
        )

        self.assertTrue(result.isError)

    def test_missing_token_cannot_view_cart(self):
        result = asyncio.run(
            call_mcp_tool(
                "view_cart",
                token=None,
            )
        )

        self.assertTrue(result.isError)

    def test_missing_token_cannot_preview_order(self):
        result = asyncio.run(
            call_mcp_tool(
                "preview_order",
                token=None,
            )
        )

        self.assertTrue(result.isError)

    def test_public_restaurant_search_needs_no_token(self):
        result = asyncio.run(
            call_mcp_tool(
                "search_restaurants",
                {"city": "Bengaluru"},
                token=None,
            )
        )

        self.assertFalse(result.isError)

    def test_public_menu_needs_no_token(self):
        result = asyncio.run(
            call_mcp_tool(
                "get_menu",
                {"restaurant_id": "R001"},
                token=None,
            )
        )

        self.assertFalse(result.isError)


if __name__ == "__main__":
    unittest.main(verbosity=2)
