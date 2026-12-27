
import os
import time
from contextlib import AsyncExitStack

from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai import errors
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from agent import agent as core


load_dotenv()


class WebAgent:
    """Persistent Gemini + MCP session for one authenticated user."""

    def __init__(self, token: str):
        self.token = token
        self.client = None
        self.chat = None
        self.session = None
        self.exit_stack = AsyncExitStack()

        self.user_profile = None
        self.available_tools = set()
        self.menu_lookup = {}
        self.pending_confirmation = None
        self.last_activity = time.time()

    async def start(self):
        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is missing.")

        headers = {"Authorization": f"Bearer {self.token}"}

        read_stream, write_stream, _ = await self.exit_stack.enter_async_context(
            streamablehttp_client(
                core.MCP_SERVER_URL,
                headers=headers,
            )
        )

        self.session = await self.exit_stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )

        await self.session.initialize()

        result = await self.session.list_tools()
        self.available_tools = {tool.name for tool in result.tools}

        required = {
            "get_my_profile",
            "preview_order",
            "place_order",
        }

        missing = required - self.available_tools

        if missing:
            raise RuntimeError(
                f"Missing MCP tools: {sorted(missing)}"
            )

        profile_result = await self.session.call_tool(
            "get_my_profile",
            {},
        )

        parsed = core.parse_mcp_result(profile_result)

        if parsed["is_error"]:
            raise RuntimeError(
                "Could not load the authenticated profile."
            )

        self.user_profile = next(
            (
                item
                for item in parsed["content"]
                if isinstance(item, dict)
            ),
            None,
        )

        if not self.user_profile:
            raise RuntimeError(
                "Invalid user profile returned by MCP."
            )

        self.client = genai.Client(api_key=api_key)

        gemini_tools = core.build_gemini_tools([
            tool
            for tool in result.tools
            if tool.name not in (
                "get_my_profile",
                "place_order",
            )
        ])

        system_instruction = (
            core.SYSTEM_PROMPT
            + "\n\n"
            + core.build_profile_context(self.user_profile)
            + """

ORDER PLACEMENT SECURITY

1. You may call preview_order to prepare an order summary.
2. Never claim an order has been placed because preview_order succeeded.
3. The application handles explicit confirmation.
4. Never call place_order.
5. Never invent an order ID or confirmation ID.
6. Show the restaurant, dishes, quantities, prices and total.
7. Wait for explicit user confirmation.
8. Orders above ₹2,000 require a separate approval.
9. Never describe a preview as a completed order.
"""
        )

        self.chat = self.client.chats.create(
            model=core.MODEL_NAME,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=gemini_tools,
                temperature=0,
            ),
        )

    async def close(self):
        try:
            await self.exit_stack.aclose()
        finally:
            if self.client:
                self.client.close()

    async def send(self, message: str):
        message = message.strip()

        if not message:
            raise ValueError("Message cannot be empty.")

        self.last_activity = time.time()
        tool_trace = []

        # Handle pending order confirmation in Python.
        # Gemini cannot bypass this confirmation mechanism.
        if self.pending_confirmation is not None:
            handled, reply = await self._handle_confirmation(message)

            if handled:
                return {
                    "reply": reply,
                    "tool_calls": tool_trace,
                    "cart": await self._get_cart(),
                    "pending_confirmation": self.pending_confirmation,
                }

        requested_restaurant = core.extract_requested_restaurant(
            message
        )

        requested_city = core.extract_requested_city(
            message
        )

        deadline = core.extract_requested_deadline_minutes(
            message
        )

        try:
            response = core.send_gemini_message(
                self.chat,
                message,
            )

            for round_number in range(core.MAX_TOOL_ROUNDS):

                function_calls = response.function_calls

                # No more tool calls: prepare final response.
                if not function_calls:

                    # Always initialize final_text before validation.
                    final_text = (
                        response.text
                        or "No response generated."
                    )

                    # Dish ID validation is relevant only when
                    # a menu was retrieved during this user turn.
                    menu_was_retrieved = any(
                        call["tool"] == "get_menu"
                        for call in tool_trace
                    )

                    if menu_was_retrieved:
                        final_text = core.validate_recommendation_ids(
                            final_text,
                            self.menu_lookup,
                        )

                    # Prevent unsupported allergen-free claims.
                    final_text = core.sanitize_unverified_allergen_claims(
                        final_text,
                        self.user_profile,
                    )

                    return {
                        "reply": final_text,
                        "tool_calls": tool_trace,
                        "cart": await self._get_cart(),
                        "pending_confirmation": self.pending_confirmation,
                    }

                function_responses = []

                for function_call in function_calls:

                    name = function_call.name
                    arguments = dict(function_call.args or {})

                    tool_trace.append({
                        "tool": name,
                        "arguments": arguments,
                        "status": "running",
                    })

                    result = await core.execute_mcp_tool(
                        session=self.session,
                        tool_name=name,
                        arguments=arguments,
                        available_tools=self.available_tools,
                        user_profile=self.user_profile,
                        requested_restaurant=requested_restaurant,
                        requested_city=requested_city,
                        requested_deadline_minutes=deadline,
                        menu_lookup=self.menu_lookup,
                    )

                    tool_trace[-1]["status"] = (
                        "error"
                        if result.get("is_error")
                        else "completed"
                    )

                    tool_trace[-1]["result"] = result

                    # Save pending confirmation after a successful preview.
                    if (
                        name == "preview_order"
                        and not result.get("is_error")
                    ):
                        self.pending_confirmation = (
                            core.create_pending_confirmation(result)
                        )

                    function_responses.append(
                        types.Part.from_function_response(
                            name=name,
                            response={"result": result},
                        )
                    )

                response = core.send_gemini_message(
                    self.chat,
                    function_responses,
                )

            return {
                "reply": (
                    "I reached the maximum number of tool calls. "
                    "Please try a simpler request."
                ),
                "tool_calls": tool_trace,
                "cart": await self._get_cart(),
                "pending_confirmation": self.pending_confirmation,
            }

        except errors.ServerError:
            return {
                "reply": (
                    "The AI service is temporarily unavailable. "
                    "Please try again."
                ),
                "tool_calls": tool_trace,
                "cart": await self._get_cart(),
                "pending_confirmation": self.pending_confirmation,
            }

    async def _get_cart(self):
        try:
            if "view_cart" not in self.available_tools:
                return None

            result = await self.session.call_tool(
                "view_cart",
                {},
            )

            parsed = core.parse_mcp_result(result)

            if parsed["is_error"]:
                return None

            return parsed["content"]

        except Exception:
            return None

    async def _handle_confirmation(self, message: str):

        confirmation = self.pending_confirmation

        # Explicit cancellation.
        if core.is_explicit_no(message):
            self.pending_confirmation = None

            return (
                True,
                "Order confirmation cancelled. No order has been placed.",
            )

        # Ambiguous responses cannot confirm an order.
        if not core.is_explicit_yes(message):
            return (
                True,
                (
                    "I still have a pending order preview. "
                    "Please reply 'yes' to confirm or 'no' to cancel it. "
                    "To change the order, cancel this preview first."
                ),
            )

        requires_extra = confirmation.get(
            "additional_confirmation_required",
            False,
        )

        # First approval for orders above ₹2,000.
        if (
            requires_extra
            and confirmation.get("stage")
            == "awaiting_order_confirmation"
        ):
            confirmation["stage"] = (
                "awaiting_large_order_confirmation"
            )

            return (
                True,
                (
                    "This order exceeds ₹2,000. "
                    f"The total is ₹{confirmation['total']:.2f}. "
                    "Please reply 'yes' to approve this amount "
                    "or 'no' to cancel."
                ),
            )

        # Validate the second approval stage.
        if (
            requires_extra
            and confirmation.get("stage")
            != "awaiting_large_order_confirmation"
        ):
            self.pending_confirmation = None

            return (
                True,
                "Confirmation state is invalid. Please request a fresh preview.",
            )

        # Only Python can call place_order after explicit confirmation.
        result = await core.place_confirmed_order(
            session=self.session,
            confirmation=confirmation,
            confirm_large_order=requires_extra,
        )

        self.pending_confirmation = None

        if result.get("is_error"):
            return (
                True,
                "I could not place the order. Please check your cart and try again.",
            )

        order = core.find_dict_with_key(
            result.get("content", []),
            "order_id",
        )

        if not order:
            return (
                True,
                "The backend response did not contain verifiable order details.",
            )

        return (
            True,
            (
                "Your order was placed successfully!\n\n"
                f"**Order ID:** {order.get('order_id')}\n\n"
                f"**Restaurant:** {order.get('restaurant')}\n\n"
                f"**Total:** ₹{order.get('total_amount')}\n\n"
                f"**Status:** {order.get('status')}"
            ),
        )
