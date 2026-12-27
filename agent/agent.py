
import asyncio
import copy
import json
import os
import random
import re
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai import errors

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from agent.prompts import SYSTEM_PROMPT


load_dotenv()

MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

MCP_SERVER_URL = os.getenv(
    "MCP_SERVER_URL",
    "http://127.0.0.1:8001/mcp",
)

MAX_TOOL_ROUNDS = 8
MAX_GEMINI_RETRIES = 2
MIN_GEMINI_REQUEST_INTERVAL = 5.0

LARGE_ORDER_THRESHOLD = 2000

SUPPORTED_CITIES = (
    "bengaluru",
    "bangalore",
    "mumbai",
    "delhi",
    "hyderabad",
    "chennai",
    "pune",
)

_last_gemini_request_time = 0.0


# --------------------------------------------------
# 1. GEMINI REQUEST WITH RATE LIMITING AND RETRIES
# --------------------------------------------------

def send_gemini_message(chat, message):
    global _last_gemini_request_time

    for attempt in range(MAX_GEMINI_RETRIES + 1):

        elapsed = time.monotonic() - _last_gemini_request_time

        if elapsed < MIN_GEMINI_REQUEST_INTERVAL:
            time.sleep(MIN_GEMINI_REQUEST_INTERVAL - elapsed)

        try:
            response = chat.send_message(message)
            _last_gemini_request_time = time.monotonic()
            return response

        except errors.APIError as exc:
            _last_gemini_request_time = time.monotonic()
            status_code = getattr(exc, "code", None)

            if status_code not in (429, 500, 502, 503, 504):
                raise

            if attempt == MAX_GEMINI_RETRIES:
                raise

            if status_code == 429:
                delay = 35 * (attempt + 1)
            else:
                delay = min(
                    2 ** attempt + random.uniform(0, 1),
                    10,
                )

            print(
                f"\nGemini API temporarily unavailable "
                f"({status_code}). Retrying in {delay:.1f}s..."
            )
            time.sleep(delay)


# --------------------------------------------------
# 2. MCP SCHEMA CONVERSION
# --------------------------------------------------

def clean_schema(schema: dict) -> dict:
    schema = copy.deepcopy(schema)

    schema.pop("title", None)
    schema.pop("default", None)

    if "anyOf" in schema:
        options = schema.pop("anyOf")

        non_null_options = [
            option
            for option in options
            if option.get("type") != "null"
        ]

        if len(non_null_options) == 1:
            schema.update(non_null_options[0])

    if "properties" in schema:
        schema["properties"] = {
            name: clean_schema(value)
            for name, value in schema["properties"].items()
        }

    if "items" in schema:
        schema["items"] = clean_schema(schema["items"])

    return schema


def build_gemini_tools(mcp_tools):
    declarations = []

    for tool in mcp_tools:
        declarations.append(
            types.FunctionDeclaration(
                name=tool.name,
                description=tool.description or "",
                parameters_json_schema=clean_schema(
                    tool.inputSchema
                ),
            )
        )

    return [
        types.Tool(function_declarations=declarations)
    ]


# --------------------------------------------------
# 3. MCP RESPONSE PARSING
# --------------------------------------------------

def parse_mcp_result(result):
    structured_content = getattr(
        result,
        "structuredContent",
        None,
    )

    if structured_content is None:
        structured_content = getattr(
            result,
            "structured_content",
            None,
        )

    content = []

    if structured_content is not None:
        content.append(structured_content)
    else:
        for item in getattr(result, "content", []) or []:
            if not hasattr(item, "text"):
                continue

            try:
                content.append(json.loads(item.text))
            except (json.JSONDecodeError, TypeError):
                content.append(item.text)

    return {
        "is_error": bool(getattr(result, "isError", False)),
        "content": content,
    }


def find_list_in_response(value):
    wrapper_keys = (
        "result",
        "dishes",
        "items",
        "data",
    )

    if isinstance(value, dict):
        for key in wrapper_keys:
            if key in value:
                found = find_list_in_response(value[key])
                if found is not None:
                    return found

        return None

    if isinstance(value, list):
        if (
            len(value) == 1
            and isinstance(value[0], dict)
            and any(key in value[0] for key in wrapper_keys)
        ):
            return find_list_in_response(value[0])

        if all(
            isinstance(item, dict)
            and not any(key in item for key in wrapper_keys)
            for item in value
        ):
            return value

        for item in value:
            found = find_list_in_response(item)
            if found is not None:
                return found

    return None


def extract_menu_data(parsed_result):
    for item in parsed_result.get("content", []):
        found = find_list_in_response(item)
        if found is not None:
            return found

    return None


def find_dict_with_key(value, required_key):
    if isinstance(value, dict):
        if required_key in value:
            return value

        for nested_value in value.values():
            found = find_dict_with_key(
                nested_value,
                required_key,
            )
            if found is not None:
                return found

    elif isinstance(value, list):
        for item in value:
            found = find_dict_with_key(
                item,
                required_key,
            )
            if found is not None:
                return found

    return None


# --------------------------------------------------
# 4. RESTAURANT NAME AND CITY EXTRACTION
# --------------------------------------------------

def extract_requested_city(user_message: str) -> str | None:
    pattern = (
        r"\b(?:in|at|near)\s+("
        + "|".join(SUPPORTED_CITIES)
        + r")\b"
    )

    match = re.search(pattern, user_message, re.IGNORECASE)

    if not match:
        return None

    city = match.group(1).lower()

    if city in ("bangalore", "bengaluru"):
        return "Bengaluru"

    return city.capitalize()


def extract_requested_restaurant(
    user_message: str,
) -> str | None:
    pattern = (
        r"\b(?:menu|dishes|food options)\s+"
        r"(?:of|for|at)\s+(.+?)\s+"
        r"\b(?:in|at|near)\s+("
        + "|".join(SUPPORTED_CITIES)
        + r")\b"
    )

    match = re.search(pattern, user_message, re.IGNORECASE)

    if match:
        return match.group(1).strip(" .,!?'\"")

    return None


def normalize_name(name: str) -> str:
    return re.sub(
        r"[^a-z0-9]+",
        " ",
        str(name).lower(),
    ).strip()


def match_restaurant(
    restaurants: list,
    requested_name: str,
) -> dict | None:
    requested = normalize_name(requested_name)

    valid_restaurants = [
        restaurant
        for restaurant in restaurants
        if (
            isinstance(restaurant, dict)
            and restaurant.get("id")
            and restaurant.get("name")
        )
    ]

    for restaurant in valid_restaurants:
        if normalize_name(restaurant["name"]) == requested:
            return restaurant

    matches = []

    for restaurant in valid_restaurants:
        name = normalize_name(restaurant["name"])

        if requested in name or name in requested:
            matches.append(restaurant)

    return matches[0] if len(matches) == 1 else None


# --------------------------------------------------
# 5. PROFILE AND ALLERGEN NORMALIZATION
# --------------------------------------------------

def normalize_allergen(value) -> str:
    """
    Convert common allergen label variations to canonical names.
    """

    normalized = re.sub(
        r"[\s-]+",
        "_",
        str(value).strip().lower(),
    )

    aliases = {
        "milk": "dairy",
        "milks": "dairy",
        "peanuts": "peanut",
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "tree_nuts": "tree_nut",
        "treenut": "tree_nut",
        "treenuts": "tree_nut",
        "soya": "soy",
        "eggs": "egg",
    }

    return aliases.get(normalized, normalized)


def get_allergen_values(value) -> list:
    if value is None:
        return []

    if isinstance(value, str):
        return [
            item.strip()
            for item in re.split(r"[;,]", value)
            if item.strip()
        ]

    if isinstance(value, (list, tuple, set)):
        return [
            str(item).strip()
            for item in value
            if str(item).strip()
        ]

    return []


def extract_requested_deadline_minutes(
    user_message: str,
) -> int | None:
    if not user_message:
        return None

    pattern = (
        r"\b(?:(?:within|in|under|less than|"
        r"no more than|at most)\s*)?"
        r"(\d{1,3})\s*"
        r"(minutes?|mins?|min|hours?|hrs?)\b"
    )

    match = re.search(pattern, user_message, re.IGNORECASE)

    if not match:
        return None

    value = int(match.group(1))
    unit = match.group(2).lower()

    if unit.startswith(("hour", "hr")):
        value *= 60

    return value


def filter_menu_dishes(
    dishes: list,
    profile: dict,
    max_prep_minutes=None,
) -> dict:
    """
    Deterministic dietary, allergen and preparation-time filtering.

    Missing allergen information is not treated as proof of safety.
    """

    diet = str(profile.get("diet") or "").strip().lower()

    user_allergens = {
        normalize_allergen(item)
        for item in get_allergen_values(
            profile.get("allergens")
        )
    }

    eligible_dishes = []

    excluded_diet = 0
    excluded_allergen = 0
    excluded_unknown_allergens = 0
    excluded_deadline = 0

    for dish in dishes:
        if not isinstance(dish, dict):
            continue

        veg_type = str(
            dish.get("veg_type") or ""
        ).strip().lower()

        if diet == "veg":
            diet_allowed = veg_type == "veg"

        elif diet == "jain":
            diet_allowed = (
                veg_type == "veg"
                and dish.get("jain_friendly") is True
            )

        elif diet == "eggetarian":
            diet_allowed = veg_type in ("veg", "egg")

        elif diet == "nonveg":
            diet_allowed = True

        else:
            diet_allowed = False

        if not diet_allowed:
            excluded_diet += 1
            continue

        raw_allergens = dish.get("allergens")

        dish_allergen_values = get_allergen_values(
            raw_allergens
        )

        dish_allergens = {
            normalize_allergen(item)
            for item in dish_allergen_values
        }

        if user_allergens and not dish_allergens:
            excluded_unknown_allergens += 1
            continue

        if dish_allergens & user_allergens:
            excluded_allergen += 1
            continue

        if max_prep_minutes is not None:
            try:
                prep_minutes = float(
                    dish.get("prep_minutes")
                )
            except (TypeError, ValueError):
                prep_minutes = None

            if (
                prep_minutes is None
                or prep_minutes >= max_prep_minutes
            ):
                excluded_deadline += 1
                continue

        eligible_dishes.append(dish)

    excluded_total = (
        excluded_diet
        + excluded_allergen
        + excluded_unknown_allergens
        + excluded_deadline
    )

    return {
        "eligible_dishes": eligible_dishes,
        "excluded_count": excluded_total,
        "excluded_diet_count": excluded_diet,
        "excluded_allergen_count": excluded_allergen,
        "excluded_unknown_allergen_count": (
            excluded_unknown_allergens
        ),
        "excluded_deadline_count": excluded_deadline,
        "filter_note": (
            "Only dishes meeting the user's dietary profile "
            "and recorded allergen restrictions are included. "
            "Missing allergen information is not treated as safe."
            + (
                f" Dishes with preparation time greater than "
                f"or equal to {max_prep_minutes} minutes, or "
                "with missing preparation-time information, "
                "were excluded."
                if max_prep_minutes is not None
                else ""
            )
        ),
    }


def build_profile_context(profile: dict) -> str:
    return f"""
AUTHENTICATED USER PROFILE

This profile was retrieved from the backend
using the authenticated user's Bearer token.

City: {profile.get("city")}
Dietary preference: {profile.get("diet")}
Declared allergens: {profile.get("allergens") or []}
Default budget: ₹{profile.get("default_budget")}

PROFILE RULES

1. Strictly respect the dietary preference.
2. Never recommend dishes containing declared allergens.
3. Never describe missing allergen information as safe.
4. Recommend only dishes returned by the filtered menu tool.
5. Consider the user's default budget when suggesting quantities.
6. Backend guardrails remain the final authority.
"""


# --------------------------------------------------
# 6. CITY CLARIFICATION
# --------------------------------------------------

def needs_restaurant_city_clarification(
    user_message: str,
) -> bool:
    message = user_message.lower().strip()

    menu_request = any(
        phrase in message
        for phrase in (
            "menu",
            "show me the dishes",
            "food options",
        )
    )

    if not menu_request:
        return False

    return extract_requested_city(user_message) is None


# --------------------------------------------------
# 7. EXPLICIT CONFIRMATION DETECTION
# --------------------------------------------------

def normalize_confirmation_message(message: str) -> str:
    message = message.lower().strip()
    message = re.sub(r"[.!?,;:]+", "", message)
    return re.sub(r"\s+", " ", message)



def is_explicit_yes(message: str) -> bool:
    normalized = normalize_confirmation_message(message)

    affirmative_phrases = {
        "yes",
        "yes please",
        "yeah",
        "yeah please",
        "yep",
        "yup",
        "confirm",
        "confirm order",
        "i confirm",
        "i confirm the order",
        "place the order",
        "go ahead",
        "go ahead and place the order",
        "proceed",
        "proceed with the order",
        "please proceed",
        "approved",
        "i approve",
        "yes confirm",
        "yes confirm order",
        "yes place the order",
        "yes go ahead",
        "yes go ahead and place the order",
        "yes proceed",
        "yes please confirm",
        "yes please place the order",
        "yes confirm and place my order",
        "confirm and place my order",
        "go ahead and place my order",
        "place my order",
    }

    if normalized in affirmative_phrases:
        return True

    # Reject conditional, modifying, or contradictory responses.
    unsafe_terms = {
        "but",
        "however",
        "wait",
        "change",
        "modify",
        "instead",
        "except",
        "unless",
        "maybe",
        "not",
        "dont",
        "don't",
        "cancel",
        "stop",
        "later",
    }

    words = set(normalized.split())

    if words.intersection(unsafe_terms):
        return False

    # Accept clear affirmative prefixes followed by an explicit
    # order-placement instruction.
    safe_patterns = (
        r"^(yes|yeah|yep|yup)\s+(please\s+)?"
        r"(confirm|proceed|place)\s+"
        r"(and\s+)?(place\s+)?(my\s+)?order$",

        r"^(please\s+)?go ahead and place "
        r"(my\s+)?order$",

        r"^confirm and place (my )?order$",
        r"^confirm the order$",

        r"^go ahead and place it$",

        r"^(yes|yeah|yep|yup)\s+(please\s+)?"
        r"go ahead and place it$",

        r"^(yes|yeah|yep|yup)\s+(please\s+)?"
        r"confirm and place my order$",
    )

    return any(
        re.fullmatch(pattern, normalized)
        for pattern in safe_patterns
    )


def is_explicit_no(message: str) -> bool:
    normalized = normalize_confirmation_message(message)

    negative_phrases = {
        "no",
        "no thanks",
        "no thank you",
        "cancel",
        "cancel the order",
        "do not place the order",
        "dont place the order",
        "don't place the order",
        "stop",
        "not now",
        "i decline",
        "decline",
    }

    return normalized in negative_phrases



# --------------------------------------------------
# 8. ORDER CONFIRMATION STATE
# --------------------------------------------------

def create_pending_confirmation(
    preview_result: dict,
) -> dict | None:
    if preview_result.get("is_error"):
        return None

    preview = find_dict_with_key(
        preview_result.get("content", []),
        "confirmation_id",
    )

    if preview is None:
        return None

    confirmation_id = preview.get("confirmation_id")

    if not isinstance(confirmation_id, str) or not confirmation_id.strip():
        return None

    try:
        total = float(preview.get("total"))
    except (TypeError, ValueError):
        return None

    if total < 0:
        return None

    backend_requires_extra = preview.get(
        "additional_confirmation_required",
        False,
    )

    if isinstance(backend_requires_extra, str):
        backend_requires_extra = (
            backend_requires_extra.strip().lower()
            in ("true", "1", "yes")
        )

    # Independent agent-side threshold check.
    requires_large_order_approval = (
        bool(backend_requires_extra)
        or total > LARGE_ORDER_THRESHOLD
    )

    return {
        "confirmation_id": confirmation_id,
        "total": total,
        "restaurant": preview.get("restaurant"),
        "additional_confirmation_required": (
            requires_large_order_approval
        ),
        "expires_in_minutes": preview.get(
            "expires_in_minutes",
            10,
        ),
        "stage": "awaiting_order_confirmation",
    }


async def place_confirmed_order(
    session,
    confirmation: dict,
    confirm_large_order: bool = False,
) -> dict:
    """
    The only agent function allowed to place an order.

    Backend validation of confirmation ownership, expiry,
    cart snapshot and approval remains mandatory.
    """

    confirmation_id = confirmation.get("confirmation_id")

    if not isinstance(confirmation_id, str) or not confirmation_id:
        return {
            "is_error": True,
            "message": "No valid confirmation ID is available.",
            "content": [],
        }

    print("\nExecuting MCP tool: place_order")

    arguments = {
        "confirmation_id": confirmation_id,
        "confirm_large_order": confirm_large_order,
    }

    try:
        result = await session.call_tool(
            "place_order",
            arguments,
        )

        parsed_result = parse_mcp_result(result)

        print(
            "Order placement:",
            "failed" if parsed_result["is_error"] else "completed",
        )

        return parsed_result

    except Exception as exc:
        print(
            f"\nERROR placing order: "
            f"{type(exc).__name__}: {exc}"
        )

        return {
            "is_error": True,
            "message": (
                f"Order placement failed: "
                f"{type(exc).__name__}: {exc}"
            ),
            "content": [],
        }


def handle_order_result(result: dict) -> None:
    if result.get("is_error"):
        print("\nTwiggy Genie: I could not place your order.")

        for item in result.get("content", []):
            print(item)

        if result.get("message"):
            print(result["message"])

        print(
            "\nPlease check your cart before attempting "
            "another order."
        )
        return

    order_data = find_dict_with_key(
        result.get("content", []),
        "order_id",
    )

    if order_data is None:
        print(
            "\nTwiggy Genie: The backend returned a response, "
            "but I could not verify the order details."
        )
        return

    print("\nTwiggy Genie: Your order was placed successfully!")
    print(f"Order ID: {order_data.get('order_id')}")
    print(f"Restaurant: {order_data.get('restaurant')}")
    print(f"Total: ₹{order_data.get('total_amount')}")
    print(f"Status: {order_data.get('status')}")


async def process_pending_confirmation(
    session,
    user_message: str,
    pending_confirmation: dict | None,
):
    """
    Returns:
        (handled, updated_pending_confirmation)
    """

    if pending_confirmation is None:
        return False, None

    if is_explicit_no(user_message):
        print(
            "\nTwiggy Genie: Order confirmation cancelled. "
            "No order has been placed."
        )
        return True, None

    if not is_explicit_yes(user_message):
        print(
            "\nTwiggy Genie: I did not receive an explicit "
            "confirmation, so I will not place the order."
        )
        print(
            "The previous confirmation is no longer active "
            "in this conversation. Modify your cart or request "
            "a fresh order preview."
        )
        return False, None

    requires_extra = pending_confirmation.get(
        "additional_confirmation_required",
        False,
    )

    if (
        requires_extra
        and pending_confirmation.get("stage")
        == "awaiting_order_confirmation"
    ):
        pending_confirmation["stage"] = (
            "awaiting_large_order_confirmation"
        )

        print("\nTwiggy Genie: This order exceeds ₹2,000.")
        print(
            f"Your order total is "
            f"₹{pending_confirmation['total']:.2f}."
        )
        print(
            "Please explicitly approve this amount "
            "before I place the order."
        )
        print("Reply 'yes' to approve or 'no' to cancel.")

        return True, pending_confirmation

    if (
        requires_extra
        and pending_confirmation.get("stage")
        != "awaiting_large_order_confirmation"
    ):
        print(
            "\nTwiggy Genie: The confirmation state is invalid. "
            "Please request a fresh order preview."
        )
        return True, None

    result = await place_confirmed_order(
        session=session,
        confirmation=pending_confirmation,
        confirm_large_order=requires_extra,
    )

    handle_order_result(result)
    return True, None


# --------------------------------------------------
# 9. DETERMINISTIC RECOMMENDATION VALIDATION
# --------------------------------------------------

def normalize_dish_name(name: str) -> str:
    return re.sub(
        r"[^a-z0-9]+",
        " ",
        str(name).casefold(),
    ).strip()


def sanitize_unverified_allergen_claims(
    response_text: str,
    profile: dict,
) -> str:
    """
    Rewrite unsupported allergen-free claims for allergens
    declared in the user's profile.

    This does not establish that a dish is allergen-free.
    """

    if not response_text:
        return response_text

    claim_patterns = {
        "gluten": r"\bgluten[\s-]*free\b",
        "dairy": r"\b(dairy|milk)[\s-]*free\b",
        "peanut": r"\bpeanuts?[\s-]*free\b",
        "tree_nut": r"\btree[\s-]*nuts?[\s-]*free\b",
        "soy": r"\bsoy[\s-]*free\b",
        "egg": r"\beggs?[\s-]*free\b",
    }

    user_allergens = {
        normalize_allergen(item)
        for item in get_allergen_values(
            profile.get("allergens")
        )
    }

    sanitized = response_text

    for allergen, pattern in claim_patterns.items():
        if allergen not in user_allergens:
            continue

        sanitized, count = re.subn(
            pattern,
            f"not verified for {allergen.replace('_', ' ')}",
            sanitized,
            flags=re.IGNORECASE,
        )

        if count:
            print(
                f"WARNING: Rewrote {count} unsupported "
                f"{allergen} allergen-free claim(s)."
            )

    return sanitized


def validate_recommendation_ids(
    response_text: str,
    menu_lookup: dict,
) -> str:
    """
    Fail-closed validation of formatted dish recommendations.

    Removes a recommendation if:
    - It has no Dish ID.
    - It has multiple distinct Dish IDs.
    - The ID is not in the verified menu lookup.
    - The displayed name does not exactly match the menu record.
    """

    if not response_text:
        return response_text

    lines = response_text.splitlines()

    output = []
    removed_count = 0
    index = 0

    heading_pattern = re.compile(
        r"^\s*[-*]\s+\*\*(.+?)\*\*"
    )

    dish_id_pattern = re.compile(
        r"\b(D\d+)\b",
        re.IGNORECASE,
    )

    while index < len(lines):
        line = lines[index]
        heading_match = heading_pattern.match(line)

        if not heading_match:
            output.append(line)
            index += 1
            continue

        dish_name = heading_match.group(1).strip()

        block = [line]
        index += 1

        while index < len(lines):
            if heading_pattern.match(lines[index]):
                break

            block.append(lines[index])
            index += 1

        block_text = "\n".join(block)

        dish_ids = [
            match.group(1).upper()
            for match in dish_id_pattern.finditer(block_text)
        ]

        unique_dish_ids = list(dict.fromkeys(dish_ids))

        if len(unique_dish_ids) != 1:
            print(
                "\nWARNING: Removed recommendation "
                "with missing or ambiguous Dish ID:",
                dish_name,
            )
            removed_count += 1
            continue

        dish_id = unique_dish_ids[0]
        menu_record = menu_lookup.get(dish_id)

        if not isinstance(menu_record, dict):
            print(
                "\nWARNING: Removed recommendation "
                "with unverified Dish ID:",
                dish_id,
            )
            removed_count += 1
            continue

        actual_name = menu_record.get("name")

        if not actual_name:
            removed_count += 1
            continue

        if (
            normalize_dish_name(dish_name)
            != normalize_dish_name(actual_name)
        ):
            print(
                "\nWARNING: Removed mismatched recommendation:",
                {
                    "displayed_name": dish_name,
                    "dish_id": dish_id,
                },
            )
            removed_count += 1
            continue

        output.extend(block)

    if removed_count:
        output.append("")
        output.append(
            f"I excluded {removed_count} recommendation(s) "
            "because their dish IDs or names could not be "
            "verified against the retrieved menu."
        )

    return "\n".join(output)


# --------------------------------------------------
# 10. MCP TOOL EXECUTION
# --------------------------------------------------

async def execute_mcp_tool(
    session,
    tool_name,
    arguments,
    available_tools,
    user_profile,
    requested_restaurant=None,
    requested_city=None,
    requested_deadline_minutes=None,
    menu_lookup=None,
):
    """
    Execute an MCP tool requested by Gemini.

    Direct order placement is blocked.
    add_to_cart requires a verified eligible menu record.
    """

    if menu_lookup is None:
        menu_lookup = {}

    arguments = dict(arguments or {})

    # Gemini cannot place orders directly.
    if tool_name == "place_order":
        return {
            "is_error": True,
            "message": (
                "Direct order placement is not available "
                "to the language model. The Python application "
                "must handle explicit user confirmation."
            ),
            "content": [],
        }

    # Validate add_to_cart against the retrieved eligible menu.
    if tool_name == "add_to_cart":
        requested_dish_id = str(
            arguments.get("dish_id") or ""
        ).strip().upper()

        if not requested_dish_id:
            return {
                "is_error": True,
                "message": (
                    "A valid dish ID is required. "
                    "Retrieve the menu before adding a dish."
                ),
                "content": [],
            }

        verified_dish = menu_lookup.get(requested_dish_id)

        if verified_dish is None:
            print(
                "\nSECURITY: Rejected unverified dish ID:",
                requested_dish_id,
            )
            return {
                "is_error": True,
                "message": (
                    f"Dish ID {requested_dish_id} was not found "
                    "in the eligible menus retrieved during "
                    "this conversation. Retrieve the relevant "
                    "restaurant menu and select a verified dish."
                ),
                "content": [],
            }

        supplied_dish_name = (
            arguments.get("dish_name")
            or arguments.get("name")
        )

        if supplied_dish_name and (
            normalize_dish_name(supplied_dish_name)
            != normalize_dish_name(verified_dish["name"])
        ):
            return {
                "is_error": True,
                "message": (
                    "The supplied dish name does not match "
                    "the verified menu record for this dish ID."
                ),
                "content": [],
            }

        supplied_restaurant_id = arguments.get("restaurant_id")

        if (
            supplied_restaurant_id is not None
            and str(supplied_restaurant_id)
            != verified_dish["restaurant_id"]
        ):
            return {
                "is_error": True,
                "message": (
                    "The dish does not belong to the supplied "
                    "restaurant. Use the restaurant associated "
                    "with the verified menu record."
                ),
                "content": [],
            }

        print(
            "\nVerified dish before add_to_cart:",
            requested_dish_id,
        )

    if tool_name not in available_tools:
        return {
            "is_error": True,
            "message": f"Unknown MCP tool: {tool_name}",
            "content": [],
        }

    try:
        if tool_name == "search_restaurants" and requested_restaurant:
            if not requested_city:
                return {
                    "is_error": True,
                    "message": "Restaurant city is missing.",
                    "content": [],
                }

            arguments = {
                "city": requested_city
            }

            print(
                "\nResolving restaurant:",
                requested_restaurant,
            )

        print(f"\nExecuting MCP tool: {tool_name}")

        result = await session.call_tool(
            tool_name,
            arguments,
        )

        parsed_result = parse_mcp_result(result)

        if parsed_result["is_error"]:
            print("MCP tool returned an error.")
            return parsed_result

        # Resolve an explicitly requested restaurant.
        if tool_name == "search_restaurants" and requested_restaurant:
            restaurants = find_list_in_response(
                parsed_result["content"]
            )

            if restaurants is None:
                return {
                    "is_error": True,
                    "message": (
                        "Restaurant search returned "
                        "an unrecognized response."
                    ),
                    "content": [],
                }

            matched_restaurant = match_restaurant(
                restaurants,
                requested_restaurant,
            )

            if matched_restaurant is None:
                return {
                    "is_error": True,
                    "message": (
                        f"Could not uniquely identify "
                        f"'{requested_restaurant}' in "
                        f"{requested_city}. Ask the user "
                        "to clarify the restaurant name."
                    ),
                    "content": [],
                }

            parsed_result["content"] = [
                [matched_restaurant]
            ]

        # Filter menus and build the verified lookup.
        if tool_name == "get_menu":
            menu_data = extract_menu_data(parsed_result)

            if menu_data is None:
                return {
                    "is_error": True,
                    "message": (
                        "The menu response did not contain "
                        "a recognizable list of dishes."
                    ),
                    "content": [],
                }

            filtered_menu = filter_menu_dishes(
                dishes=menu_data,
                profile=user_profile,
                max_prep_minutes=requested_deadline_minutes,
            )

            eligible_dishes = filtered_menu["eligible_dishes"]

            restaurant_ids = {
                str(dish.get("restaurant_id"))
                for dish in menu_data
                if (
                    isinstance(dish, dict)
                    and dish.get("restaurant_id") is not None
                )
            }

            # Remove old records for the same restaurants.
            for existing_id, existing_record in list(
                menu_lookup.items()
            ):
                existing_restaurant_id = (
                    existing_record.get("restaurant_id")
                )

                if (
                    existing_restaurant_id is not None
                    and str(existing_restaurant_id) in restaurant_ids
                ):
                    del menu_lookup[existing_id]

            saved_count = 0

            for dish in eligible_dishes:
                dish_id = str(
                    dish.get("id") or ""
                ).strip().upper()

                dish_name = str(
                    dish.get("name") or ""
                ).strip()

                restaurant_id = dish.get("restaurant_id")

                if (
                    not dish_id
                    or not dish_name
                    or restaurant_id is None
                ):
                    continue

                menu_lookup[dish_id] = {
                    "id": dish_id,
                    "name": dish_name,
                    "restaurant_id": str(restaurant_id),
                    "price": dish.get("price"),
                    "veg_type": dish.get("veg_type"),
                    "allergens": dish.get("allergens"),
                    "jain_friendly": dish.get("jain_friendly"),
                    "prep_minutes": dish.get("prep_minutes"),
                }

                saved_count += 1

            parsed_result["content"] = [
                filtered_menu
            ]

            print(
                "\nMenu filtering summary:",
                {
                    "received": len(menu_data),
                    "eligible": len(eligible_dishes),
                    "excluded": filtered_menu["excluded_count"],
                    "diet_excluded": filtered_menu[
                        "excluded_diet_count"
                    ],
                    "allergen_excluded": filtered_menu[
                        "excluded_allergen_count"
                    ],
                    "unknown_allergen_excluded": filtered_menu[
                        "excluded_unknown_allergen_count"
                    ],
                    "deadline_excluded": filtered_menu[
                        "excluded_deadline_count"
                    ],
                    "records_saved": saved_count,
                    "verified_lookup_size": len(menu_lookup),
                },
            )

        print(
            "Tool completed:",
            tool_name,
            "| error:",
            parsed_result["is_error"],
        )

        return parsed_result

    except Exception as exc:
        print(
            f"\nERROR executing MCP tool {tool_name}: "
            f"{type(exc).__name__}: {exc}"
        )

        return {
            "is_error": True,
            "message": (
                f"Tool execution failed: "
                f"{type(exc).__name__}: {exc}"
            ),
            "content": [],
        }


# --------------------------------------------------
# 11. PERSISTENT AGENT CONVERSATION
# --------------------------------------------------

async def run_conversation(token: str):
    if not token:
        raise ValueError(
            "A valid TWIGGY_TOKEN is required."
        )

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is missing from .env"
        )

    client = genai.Client(api_key=api_key)

    headers = {
        "Authorization": f"Bearer {token}"
    }

    try:
        async with streamablehttp_client(
            MCP_SERVER_URL,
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

                mcp_result = await session.list_tools()

                available_tools = {
                    tool.name
                    for tool in mcp_result.tools
                }

                required_tools = (
                    "get_my_profile",
                    "preview_order",
                    "place_order",
                )

                for required_tool in required_tools:
                    if required_tool not in available_tools:
                        raise RuntimeError(
                            f"The MCP server does not expose "
                            f"{required_tool}."
                        )

                print(
                    "\nFetching authenticated user profile..."
                )

                profile_result = await session.call_tool(
                    "get_my_profile",
                    {},
                )

                parsed_profile = parse_mcp_result(
                    profile_result
                )

                if parsed_profile["is_error"]:
                    raise RuntimeError(
                        "Unable to retrieve the authenticated "
                        "user's profile."
                    )

                user_profile = next(
                    (
                        item
                        for item in parsed_profile["content"]
                        if isinstance(item, dict)
                    ),
                    None,
                )

                if user_profile is None:
                    raise RuntimeError(
                        "The authenticated user profile is invalid."
                    )

                print(
                    "Profile loaded:",
                    {
                        "city": user_profile.get("city"),
                        "diet": user_profile.get("diet"),
                        "allergens": user_profile.get("allergens"),
                        "default_budget": user_profile.get(
                            "default_budget"
                        ),
                    },
                )

                gemini_tool_list = [
                    tool
                    for tool in mcp_result.tools
                    if tool.name not in (
                        "get_my_profile",
                        "place_order",
                    )
                ]

                gemini_tools = build_gemini_tools(
                    gemini_tool_list
                )

                print(
                    "\nMCP tools discovered:",
                    sorted(available_tools),
                )

                system_instruction = (
                    SYSTEM_PROMPT
                    + "\n\n"
                    + build_profile_context(user_profile)
                    + """

ORDER PLACEMENT SECURITY

1. You may call preview_order to prepare an order summary.
2. Never claim an order has been placed because preview_order succeeded.
3. The application, not you, handles explicit confirmation.
4. Never attempt to call place_order.
5. Never invent an order ID or confirmation ID.
6. After preview_order, clearly show the restaurant,
   dishes, quantities, prices, and total.
7. Ask the user to explicitly confirm the order.
8. For totals above ₹2,000, the application requests
   a separate approval.
9. Never describe a preview as a completed order.
"""
                )

                chat = client.chats.create(
                    model=MODEL_NAME,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        tools=gemini_tools,
                        temperature=0,
                    ),
                )

                pending_confirmation = None
                menu_lookup = {}

                print("\nWelcome to Twiggy Genie!")
                print(
                    "You can continue the conversation "
                    "without restarting the agent."
                )
                print("Type 'exit' or 'quit' to stop.\n")

                while True:
                    user_message = input("\nYou: ").strip()

                    if not user_message:
                        continue

                    if user_message.lower() in ("exit", "quit"):
                        print("\nTwiggy Genie: Goodbye!")
                        break

                    try:
                        if pending_confirmation is not None:
                            handled, pending_confirmation = (
                                await process_pending_confirmation(
                                    session=session,
                                    user_message=user_message,
                                    pending_confirmation=(
                                        pending_confirmation
                                    ),
                                )
                            )

                            if handled:
                                continue

                        requested_restaurant = (
                            extract_requested_restaurant(
                                user_message
                            )
                        )

                        requested_city = extract_requested_city(
                            user_message
                        )

                        requested_deadline_minutes = (
                            extract_requested_deadline_minutes(
                                user_message
                            )
                        )

                        if requested_deadline_minutes is not None:
                            print(
                                "\nRequested preparation-time filter:",
                                requested_deadline_minutes,
                                "minutes",
                            )

                        response = send_gemini_message(
                            chat,
                            user_message,
                        )

                        for round_number in range(MAX_TOOL_ROUNDS):
                            function_calls = response.function_calls

                            if not function_calls:
                                final_text = (
                                    response.text
                                    or "No response generated."
                                )

                                validated_text = (
                                    validate_recommendation_ids(
                                        response_text=final_text,
                                        menu_lookup=menu_lookup,
                                    )
                                )

                                validated_text = (
                                    sanitize_unverified_allergen_claims(
                                        response_text=validated_text,
                                        profile=user_profile,
                                    )
                                )

                                print(
                                    "\nTwiggy Genie:",
                                    validated_text,
                                )
                                break

                            print(
                                f"\nTool round: {round_number + 1}"
                            )

                            function_responses = []

                            for function_call in function_calls:
                                tool_name = function_call.name

                                arguments = dict(
                                    function_call.args or {}
                                )

                                tool_result = await execute_mcp_tool(
                                    session=session,
                                    tool_name=tool_name,
                                    arguments=arguments,
                                    available_tools=available_tools,
                                    user_profile=user_profile,
                                    requested_restaurant=(
                                        requested_restaurant
                                    ),
                                    requested_city=requested_city,
                                    requested_deadline_minutes=(
                                        requested_deadline_minutes
                                    ),
                                    menu_lookup=menu_lookup,
                                )

                                if (
                                    tool_name == "preview_order"
                                    and not tool_result["is_error"]
                                ):
                                    new_confirmation = (
                                        create_pending_confirmation(
                                            tool_result
                                        )
                                    )

                                    if new_confirmation is None:
                                        print(
                                            "\nWARNING: Order preview "
                                            "succeeded, but a valid "
                                            "confirmation could not "
                                            "be extracted."
                                        )
                                    else:
                                        pending_confirmation = (
                                            new_confirmation
                                        )

                                        print("\nOrder preview saved.")
                                        print(
                                            "Restaurant:",
                                            pending_confirmation[
                                                "restaurant"
                                            ],
                                        )
                                        print(
                                            "Total:",
                                            f"₹{pending_confirmation['total']:.2f}",
                                        )
                                        print(
                                            "Large order:",
                                            pending_confirmation[
                                                "additional_confirmation_required"
                                            ],
                                        )
                                        print(
                                            "Confirmation expires in:",
                                            pending_confirmation[
                                                "expires_in_minutes"
                                            ],
                                            "minutes",
                                        )

                                function_responses.append(
                                    types.Part.from_function_response(
                                        name=tool_name,
                                        response={
                                            "result": tool_result
                                        },
                                    )
                                )

                            response = send_gemini_message(
                                chat,
                                function_responses,
                            )

                        else:
                            print(
                                "\nTwiggy Genie: I reached the maximum "
                                "number of tool calls for this request. "
                                "Please try a simpler request."
                            )

                    except errors.ServerError as exc:
                        print(
                            "\nGemini service is temporarily unavailable."
                        )
                        print("Please try again.", str(exc))

                    except Exception as exc:
                        print(
                            "\nError processing your request:",
                            f"{type(exc).__name__}: {exc}",
                        )
                        print("You can try another message.")

    finally:
        client.close()


# --------------------------------------------------
# 12. CLI ENTRY POINT
# --------------------------------------------------

async def main():
    token = os.getenv("TWIGGY_TOKEN")

    if not token:
        raise ValueError(
            "TWIGGY_TOKEN is missing. "
            "Set it in your terminal."
        )

    await run_conversation(token)


if __name__ == "__main__":
    asyncio.run(main())
