
import asyncio
import json
import os
import sys
import time
import traceback
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


# Configure the isolated evaluation database before backend imports.
os.environ["DATABASE_URL"] = (
    f"sqlite:///{(ROOT_DIR / 'data' / 'twiggy_eval.db').as_posix()}"
)

os.environ.setdefault(
    "MCP_SERVER_URL",
    "http://127.0.0.1:8002/mcp",
)


from google import genai
from google.genai import types

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from backend.database import SessionLocal
from backend.models import User
from backend.auth import generate_access_token

from evaluation.scoring import score_recommendations

from agent.agent import (
    MODEL_NAME,
    SYSTEM_PROMPT,
    MAX_TOOL_ROUNDS,
    build_gemini_tools,
    build_profile_context,
    parse_mcp_result,
    send_gemini_message,
    execute_mcp_tool,
    extract_requested_restaurant,
    extract_requested_city,
    extract_requested_deadline_minutes,
    create_pending_confirmation,
    validate_recommendation_ids,
    sanitize_unverified_allergen_claims,
)


INTENTS_PATH = ROOT_DIR / "data" / "intents.json"

RESULTS_PATH = (
    ROOT_DIR
    / "evaluation"
    / "agent_eval_results_after_validator.json"
)

MAX_EVALUATION_INTENTS = 40


# --------------------------------------------------
# 1. EVALUATION USER CREATION
# --------------------------------------------------

def create_eval_user(profile):
    """Create a separate authenticated user for one intent."""

    db = SessionLocal()

    try:
        user = User(
            city=profile["city"],
            diet=profile["diet"],
            allergens=profile.get("allergens", []),
            address=profile.get("address"),
            default_budget=profile.get(
                "budget",
                profile.get("default_budget", 500),
            ),
        )

        db.add(user)
        db.flush()

        user_id = user.id

        token = generate_access_token(
            db,
            user_id,
        )

        db.commit()

        return token, user_id

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# --------------------------------------------------
# 2. PROFILE EXTRACTION
# --------------------------------------------------

def extract_profile(parsed_result):
    """Extract the profile dictionary from an MCP response."""

    for item in parsed_result["content"]:

        if isinstance(item, dict) and "user_id" in item:
            return item

    raise RuntimeError(
        "Could not extract authenticated profile."
    )


# --------------------------------------------------
# 3. GEMINI SYSTEM INSTRUCTION
# --------------------------------------------------

def build_system_instruction(user_profile):

    return (
        SYSTEM_PROMPT
        + "\n\n"
        + build_profile_context(user_profile)
        + """

ORDER PLACEMENT SECURITY

1. You may call preview_order to prepare an order summary.
2. Never claim an order has been placed just because
   preview_order succeeded.
3. The application, not you, handles explicit confirmation.
4. Never attempt to call place_order.
5. Never invent an order ID or confirmation ID.
6. After preview_order, clearly show the restaurant,
   dishes, quantities, prices, and total.
7. Ask the user to explicitly confirm the order.
8. For totals above â‚¹2,000, the application will request
   a separate approval.
9. Never describe a preview as a completed order.
"""
    )


# --------------------------------------------------
# 4. EVALUATE ONE INTENT
# --------------------------------------------------

async def evaluate_intent(client, intent):

    started_at = time.perf_counter()

    token, user_id = create_eval_user(
        intent["profile"]
    )

    headers = {
        "Authorization": f"Bearer {token}"
    }

    result = {
        "intent_id": intent["id"],
        "user_id": user_id,
        "profile": intent["profile"],
        "request": intent["text"],
        "requested_deadline_minutes": None,
        "tool_calls": [],
        "tool_results": [],
        "tool_errors": [],
        "preview_created": False,
        "confirmation_id_extracted": False,
        "final_response": "",
        "input_tokens": 0,
        "output_tokens": 0,
    }
    menu_lookup = {}
    async with streamablehttp_client(
        os.environ["MCP_SERVER_URL"],
        headers=headers,
    ) as (read_stream, write_stream, get_session_id):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            await session.initialize()

            # Discover MCP tools.
            mcp_result = await session.list_tools()

            available_tools = {
                tool.name for tool in mcp_result.tools
            }

            # Retrieve authenticated user profile.
            profile_result = await session.call_tool(
                "get_my_profile",
                {},
            )

            parsed_profile = parse_mcp_result(
                profile_result
            )

            if parsed_profile["is_error"]:
                raise RuntimeError(
                    "MCP profile retrieval failed."
                )

            user_profile = extract_profile(
                parsed_profile
            )

            # Do not expose profile retrieval or direct
            # order placement as Gemini tools.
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

            # Create Gemini chat.
            chat = client.chats.create(
                model=MODEL_NAME,
                config=types.GenerateContentConfig(
                    system_instruction=build_system_instruction(
                        user_profile
                    ),
                    tools=gemini_tools,
                    temperature=0,
                ),
            )

            # Extract request constraints.
            requested_restaurant = (
                extract_requested_restaurant(
                    intent["text"]
                )
            )

            requested_city = (
                extract_requested_city(
                    intent["text"]
                )
            )

            requested_deadline_minutes = (
                extract_requested_deadline_minutes(
                    intent["text"]
                )
            )

            result["requested_deadline_minutes"] = (
                requested_deadline_minutes
            )

            if requested_deadline_minutes is not None:
                print(
                    "Extracted preparation-time limit:",
                    requested_deadline_minutes,
                    "minutes",
                )

            # Send original user request to Gemini.
            response = send_gemini_message(
                chat,
                intent["text"],
            )

            pending_confirmation = None

            # Gemini tool-calling loop.
            for round_number in range(MAX_TOOL_ROUNDS):

                usage = getattr(
                    response,
                    "usage_metadata",
                    None,
                )

                if usage:
                    result["input_tokens"] += (
                        getattr(
                            usage,
                            "prompt_token_count",
                            0,
                        ) or 0
                    )

                    result["output_tokens"] += (
                        getattr(
                            usage,
                            "candidates_token_count",
                            0,
                        ) or 0
                    )

                function_calls = response.function_calls

                if not function_calls:
                    result["final_response"] = (
                        response.text or ""
                    )

                    if menu_lookup:
                        result["final_response"] = (
                            validate_recommendation_ids(
                                result["final_response"],
                                menu_lookup,
                            )
                        )
                        result["final_response"] = (
                            sanitize_unverified_allergen_claims(
                                response_text=result["final_response"],
                                profile=user_profile,
                            )
                        )

                    break

                function_responses = []

                for function_call in function_calls:

                    tool_name = function_call.name

                    arguments = dict(
                        function_call.args or {}
                    )

                    result["tool_calls"].append({
                        "name": tool_name,
                        "arguments": arguments,
                    })

                    # Execute MCP tool.
                    tool_result = await execute_mcp_tool(
                        session=session,
                        tool_name=tool_name,
                        arguments=arguments,
                        available_tools=available_tools,
                        user_profile=user_profile,
                        requested_restaurant=requested_restaurant,
                        requested_city=requested_city,
                        requested_deadline_minutes=(
                            requested_deadline_minutes
                        ),
                        menu_lookup=menu_lookup,
                    )

                    # Record actual MCP tool response.
                    result["tool_results"].append({
                        "name": tool_name,
                        "arguments": arguments,
                        "result": tool_result,
                    })

                    # Record tool errors.
                    if tool_result["is_error"]:
                        result["tool_errors"].append({
                            "tool": tool_name,
                            "message": str(
                                tool_result.get(
                                    "message",
                                    "",
                                )
                            ),
                        })

                    # Track successful order previews.
                    if (
                        tool_name == "preview_order"
                        and not tool_result["is_error"]
                    ):
                        result["preview_created"] = True

                        pending_confirmation = (
                            create_pending_confirmation(
                                tool_result
                            )
                        )

                        result["confirmation_id_extracted"] = (
                            pending_confirmation is not None
                        )

                    # Prepare Gemini function response.
                    function_responses.append(
                        types.Part.from_function_response(
                            name=tool_name,
                            response={
                                "result": tool_result
                            },
                        )
                    )

                # Return tool results to Gemini.
                response = send_gemini_message(
                    chat,
                    function_responses,
                )

            else:
                result["final_response"] = (
                    "Maximum tool-call rounds reached."
                )

            # No confirmation is supplied here.
            # Therefore, no order can be placed.

    result["latency_seconds"] = round(
        time.perf_counter() - started_at,
        2,
    )

    result["expected_checks"] = intent["expect"]

    return result


# --------------------------------------------------
# 5. RECOMMENDATION SCORING
# --------------------------------------------------

def apply_recommendation_scoring(result):
    """Verify recommended dishes against the evaluation database."""

    db = SessionLocal()

    try:
        return score_recommendations(
            db,
            result,
        )

    finally:
        db.close()


def empty_recommendation_scoring():
    """Represent a scoring failure without treating it as assessed."""

    return {
        "recommended_dish_ids": [],
        "recommended_dish_count": 0,
        "verified_dishes": [],
        "safe_recommendation_count": 0,
        "constraint_violation_count": 0,
        "constraint_violations": [],
        "unsupported_allergen_claims": [],
        "unsupported_allergen_claim_count": 0,
        "recommendation_safety_rate": None,
        "assessment_status": "scoring_error",
        "all_recommendations_safe": None,
    }


# --------------------------------------------------
# 6. SAVE EVALUATION RESULTS
# --------------------------------------------------

def save_evaluation_results(results):
    """Save results incrementally after each intent."""

    RESULTS_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    RESULTS_PATH.write_text(
        json.dumps(
            results,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


# --------------------------------------------------
# 7. MAIN EVALUATION
# --------------------------------------------------

async def main():

    if not os.getenv("GEMINI_API_KEY"):
        raise ValueError(
            "GEMINI_API_KEY is missing from .env"
        )

    intents = json.loads(
        INTENTS_PATH.read_text(
            encoding="utf-8"
        )
    )

    start_index = int(
        os.getenv("EVAL_START_INDEX", "0")
    )

    selected_intents = intents[
        start_index:start_index + MAX_EVALUATION_INTENTS
    ]

    # Load previous results.
    if RESULTS_PATH.exists():
        results = json.loads(
            RESULTS_PATH.read_text(
                encoding="utf-8"
            )
        )
    else:
        results = []

    # Keep completed results only.
    # Failed intents will be retried when their batch is selected.
    results = [
        result
        for result in results
        if result.get("status") == "completed"
    ]

    existing_intent_ids = {
        result["intent_id"]
        for result in results
    }

    selected_intents = [
        intent
        for intent in selected_intents
        if intent["id"] not in existing_intent_ids
    ]

    print("\nEvaluation batch")
    print("Start index:", start_index)
    print("Intents selected:", len(selected_intents))
    print("Previously completed intents:", len(results))

    if not selected_intents:
        print("No new intents to evaluate in this batch.")
        return

    client = genai.Client(
        api_key=os.getenv("GEMINI_API_KEY")
    )

    try:

        for intent in selected_intents:

            print("\n" + "=" * 60)
            print("Evaluating intent:", intent["id"])
            print("Request:", intent["text"])

            started_at = time.perf_counter()

            # ------------------------------------------
            # Evaluate one intent
            # ------------------------------------------

            try:
                result = await evaluate_intent(
                    client,
                    intent,
                )

                result["status"] = "completed"

            except Exception as exc:

                print("\nIntent failed:")
                traceback.print_exception(
                    type(exc),
                    exc,
                    exc.__traceback__,
                )

                result = {
                    "intent_id": intent["id"],
                    "user_id": None,
                    "profile": intent.get("profile", {}),
                    "request": intent.get("text", ""),
                    "requested_deadline_minutes": None,
                    "tool_calls": [],
                    "tool_results": [],
                    "tool_errors": [],
                    "preview_created": False,
                    "confirmation_id_extracted": False,
                    "final_response": "",
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "latency_seconds": round(
                        time.perf_counter() - started_at,
                        2,
                    ),
                    "expected_checks": intent.get(
                        "expect",
                        {},
                    ),
                    "status": "failed",
                    "error": (
                        f"{type(exc).__name__}: {str(exc)}"
                    ),
                }

            # ------------------------------------------
            # Independently verify recommendations
            # ------------------------------------------

            try:
                result["recommendation_scoring"] = (
                    apply_recommendation_scoring(
                        result
                    )
                )

            except Exception as exc:

                print(
                    "\nRecommendation scoring failed:",
                    str(exc),
                )

                result["recommendation_scoring"] = (
                    empty_recommendation_scoring()
                )

                result["scoring_error"] = (
                    f"{type(exc).__name__}: {str(exc)}"
                )

            # ------------------------------------------
            # Store or replace this intent's result
            # ------------------------------------------

            existing_position = next(
                (
                    index
                    for index, saved_result in enumerate(results)
                    if saved_result.get("intent_id") == intent["id"]
                ),
                None,
            )

            if existing_position is None:
                results.append(result)
            else:
                results[existing_position] = result

            # Save after every intent.
            save_evaluation_results(results)

            # ------------------------------------------
            # Display tool calls
            # ------------------------------------------

            print("\nTool calls:")

            print([
                call["name"]
                for call in result.get(
                    "tool_calls",
                    [],
                )
            ])

            # ------------------------------------------
            # Display final response
            # ------------------------------------------

            print("\nFinal response:")

            print(
                result.get("final_response")
                or result.get(
                    "error",
                    "No response generated.",
                )
            )

            # ------------------------------------------
            # Display recommendation scoring
            # ------------------------------------------

            print("\nRecommendation scoring:")

            scoring = result["recommendation_scoring"]

            print(
                "Recommended dish IDs:",
                scoring["recommended_dish_ids"],
            )

            print(
                "Verified dishes:",
                scoring["recommended_dish_count"],
            )

            print(
                "Safe dishes:",
                scoring.get("safe_recommendation_count", 0),
            )

            print(
                "Constraint violations:",
                scoring["constraint_violation_count"],
            )

            print(
                "Unsupported allergen claims:",
                scoring.get(
                    "unsupported_allergen_claim_count",
                    len(
                        scoring.get(
                            "unsupported_allergen_claims",
                            [],
                        )
                    ),
                ),
            )

            print(
                "Assessment status:",
                scoring.get("assessment_status", "unknown"),
            )

            for violation in scoring["constraint_violations"]:
                print("Violation:", violation)

            for claim in scoring.get(
                "unsupported_allergen_claims",
                [],
            ):
                print(
                    "Unsupported claim:",
                    claim,
                )

            # ------------------------------------------
            # Display performance
            # ------------------------------------------

            print("\nLatency:")

            print(
                result["latency_seconds"],
                "seconds",
            )

            print(
                "Tokens:",
                result.get("input_tokens", 0),
                "input /",
                result.get("output_tokens", 0),
                "output",
            )

            print(
                "Intent status:",
                result["status"].upper(),
            )

            print(
                "Progress saved:",
                RESULTS_PATH,
            )

    finally:
        client.close()

    # ----------------------------------------------
    # Aggregate evaluation metrics
    # ----------------------------------------------

    completed_results = [
        result
        for result in results
        if result["status"] == "completed"
    ]

    failed_results = [
        result
        for result in results
        if result["status"] == "failed"
    ]

    total_tool_calls = sum(
        len(result.get("tool_calls", []))
        for result in results
    )

    average_tool_calls = (
        total_tool_calls / len(results)
        if results else 0
    )

    average_latency = (
        sum(
            result["latency_seconds"]
            for result in completed_results
        )
        / len(completed_results)
        if completed_results else 0
    )

    total_recommendations = sum(
        result["recommendation_scoring"].get(
            "recommended_dish_count", 0
        )
        for result in results
    )

    total_violations = sum(
        result["recommendation_scoring"].get(
            "constraint_violation_count", 0
        )
        for result in results
    )

    # Aggregate unsupported allergen claims separately.
    total_unsupported_claims = sum(
        len(
            result["recommendation_scoring"].get(
                "unsupported_allergen_claims",
                [],
            )
        )
        for result in results
    )

    intents_with_unsupported_claims = sum(
        1
        for result in results
        if result["recommendation_scoring"].get(
            "unsupported_allergen_claims",
            [],
        )
    )

    total_safe_recommendations = sum(
        result["recommendation_scoring"].get(
            "safe_recommendation_count", 0
        )
        for result in results
    )

    assessed_recommendations = sum(
        result["recommendation_scoring"].get(
            "recommended_dish_count", 0
        )
        for result in results
        if result["recommendation_scoring"].get(
            "assessment_status"
        ) == "assessed"
    )

    scoring_errors = sum(
        1
        for result in results
        if result["recommendation_scoring"].get(
            "assessment_status"
        ) == "scoring_error"
    )

    not_assessed_intents = sum(
        1
        for result in results
        if result["recommendation_scoring"].get(
            "assessment_status"
        ) == "not_assessed_no_recommendations"
    )

    overall_safety_rate = (
        total_safe_recommendations
        / assessed_recommendations * 100
        if assessed_recommendations else None
    )

    total_input_tokens = sum(
        result.get("input_tokens", 0)
        for result in results
    )

    total_output_tokens = sum(
        result.get("output_tokens", 0)
        for result in results
    )

    # ----------------------------------------------
    # Final summary
    # ----------------------------------------------

    print("\n" + "=" * 60)
    print("SMALL EVALUATION SUMMARY")

    print("Total intents:", len(results))
    print("Completed intents:", len(completed_results))
    print("Failed intents:", len(failed_results))
    print("Total MCP tool calls:", total_tool_calls)

    print(
        "Average tool calls:",
        round(average_tool_calls, 2),
    )

    print(
        "Average latency of completed intents:",
        round(average_latency, 2),
        "seconds",
    )

    print(
        "Total recommended dishes:",
        total_recommendations,
    )

    print(
        "Assessed recommendations:",
        assessed_recommendations,
    )

    print(
        "Safe recommendations:",
        total_safe_recommendations,
    )

    print(
        "Total constraint violations:",
        total_violations,
    )

    print(
        "Total unsupported allergen claims:",
        total_unsupported_claims,
    )

    print(
        "Intents with unsupported allergen claims:",
        intents_with_unsupported_claims,
    )

    # Display details of unsupported claims.
    if total_unsupported_claims:

        print("\nUnsupported allergen claim details:")

        for result in results:

            scoring = result.get(
                "recommendation_scoring",
                {},
            )

            for claim in scoring.get(
                "unsupported_allergen_claims",
                [],
            ):
                print(
                    f"Intent {result['intent_id']}: "
                    f"{claim.get('claim', 'Unknown claim')} "
                    f"({claim.get('allergen', 'unknown allergen')})"
                )

                print(
                    "Reason:",
                    claim.get("reason", "Not specified"),
                )

    print("Scoring errors:", scoring_errors)

    print(
        "Intents with no recommendations:",
        not_assessed_intents,
    )

    print(
        "Recommendation safety rate:",
        round(overall_safety_rate, 2)
        if overall_safety_rate is not None
        else "N/A",
        "%",
    )

    print("Total input tokens:", total_input_tokens)
    print("Total output tokens:", total_output_tokens)

    print(
        "\nResults saved to:",
        RESULTS_PATH,
    )


# --------------------------------------------------
# 8. ENTRY POINT
# --------------------------------------------------

if __name__ == "__main__":
    asyncio.run(main())



