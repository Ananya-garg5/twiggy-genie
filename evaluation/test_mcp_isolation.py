
import asyncio
import os
import unittest

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


SERVER_URL = "http://127.0.0.1:8002/mcp"


async def call_tool_as_user(token, tool_name, arguments=None):
    headers = {
        "Authorization": f"Bearer {token}"
    }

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


class MCPIsolationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.user8_token = os.environ.get("USER8_TOKEN")
        cls.user10_token = os.environ.get("USER10_TOKEN")

        if not cls.user8_token or not cls.user10_token:
            raise RuntimeError(
                "USER8_TOKEN and USER10_TOKEN must be configured."
            )

    def test_user10_cannot_track_user8_order(self):
        result = asyncio.run(
            call_tool_as_user(
                self.user10_token,
                "track_order",
                {"order_id": 1},
            )
        )

        self.assertTrue(result.isError)

    def test_user10_cannot_cancel_user8_order(self):
        result = asyncio.run(
            call_tool_as_user(
                self.user10_token,
                "cancel_order",
                {"order_id": 5},
            )
        )

        self.assertTrue(result.isError)

    def test_user8_can_track_own_order(self):
        result = asyncio.run(
            call_tool_as_user(
                self.user8_token,
                "track_order",
                {"order_id": 1},
            )
        )

        self.assertFalse(result.isError)

    def test_users_have_separate_carts(self):
        user8_result = asyncio.run(
            call_tool_as_user(
                self.user8_token,
                "view_cart",
            )
        )

        user10_result = asyncio.run(
            call_tool_as_user(
                self.user10_token,
                "view_cart",
            )
        )

        self.assertFalse(user8_result.isError)
        self.assertFalse(user10_result.isError)

        self.assertNotEqual(
            user8_result.content[0].text,
            user10_result.content[0].text,
            "Both users unexpectedly received identical cart responses."
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
