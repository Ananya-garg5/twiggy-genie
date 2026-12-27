
import os
from fastapi import HTTPException, status
from mcp.server.fastmcp import Context, FastMCP

from backend.database import SessionLocal
from backend.auth import get_current_user

from backend.services.restaurant_service import (
    search_restaurants as search_restaurants_service,
    get_restaurant_menu,
)

from backend.services.cart_service import (
    add_to_cart as add_to_cart_service,
    view_cart as view_cart_service,
    update_cart_item as update_cart_item_service,
    remove_from_cart as remove_from_cart_service,
)

from backend.services.order_service import (
    preview_order as preview_order_service,
    place_order as place_order_service,
    track_order as track_order_service,
)

from backend.services.cancellation_service import (
    cancel_order as cancel_order_service,
)


# Create the MCP server
mcp = FastMCP(
    name="Twiggy Genie",
    stateless_http=True,
    port=int(os.getenv("MCP_PORT", "8001")),
)


# Helper: Authenticate the user from the HTTP Bearer token
def get_authenticated_user(ctx: Context, db):
    """
    Extract the Bearer token from the incoming HTTP request
    and identify the authenticated user.
    """

    request = ctx.request_context.request

    if request is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="HTTP request context is unavailable.",
        )

    authorization = request.headers.get("authorization")

    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header is missing.",
        )

    parts = authorization.split(" ", 1)

    if (
        len(parts) != 2
        or parts[0].lower() != "bearer"
        or not parts[1].strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Bearer token format.",
        )

    raw_token = parts[1].strip()

    return get_current_user(
        db=db,
        raw_token=raw_token,
    )


# MCP Tool 1: Search restaurants
@mcp.tool()
def search_restaurants(
    city: str,
    cuisine: str | None = None,
    min_rating: float | None = None,
) -> list[dict]:
    """
    Search for open restaurants in a city.
    Optionally filter by cuisine and minimum rating.
    """

    db = SessionLocal()

    try:
        restaurants = search_restaurants_service(
            db=db,
            city=city,
            cuisine=cuisine,
            min_rating=min_rating,
        )

        return [
            {
                "id": restaurant.id,
                "name": restaurant.name,
                "city": restaurant.city,
                "cuisine": restaurant.cuisine,
                "rating": restaurant.rating,
                "price_band": restaurant.price_band,
                "is_open": restaurant.is_open,
            }
            for restaurant in restaurants
        ]

    finally:
        db.close()


# MCP Tool 2: Get restaurant menu
@mcp.tool()
def get_menu(restaurant_id: str) -> list[dict]:
    """
    Get all dishes available at a restaurant.
    Requires the restaurant ID.
    """

    db = SessionLocal()

    try:
        dishes = get_restaurant_menu(
            db=db,
            restaurant_id=restaurant_id,
        )

        return [
            {
                "id": dish.id,
                "restaurant_id": dish.restaurant_id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens,
                "price": dish.price,
                "prep_minutes": dish.prep_minutes,
                "rating": dish.rating,
            }
            for dish in dishes
        ]

    finally:
        db.close()


# MCP Tool 3: Get authenticated user's profile
@mcp.tool()
def get_my_profile(ctx: Context = None) -> dict:
    """
    Get the authenticated user's profile.

    Returns city, dietary preference, allergens,
    delivery address and default budget.

    Requires a valid Bearer token.
    Users can only access their own profile.
    """

    db = SessionLocal()

    try:
        user = get_authenticated_user(
            ctx=ctx,
            db=db,
        )

        return {
            "user_id": user.id,
            "city": user.city,
            "diet": user.diet,
            "allergens": user.allergens or [],
            "address": user.address,
            "default_budget": user.default_budget,
        }

    finally:
        db.close()


# MCP Tool 4: Add dish to authenticated user's cart
@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    ctx: Context = None,
) -> dict:
    """
    Add a dish to the authenticated user's cart.

    Adds the requested quantity to the existing quantity
    if the dish is already present.

    Requires a valid Bearer token.
    Applies dietary and allergen restrictions.
    """

    db = SessionLocal()

    try:
        user = get_authenticated_user(
            ctx=ctx,
            db=db,
        )

        return add_to_cart_service(
            db=db,
            user=user,
            dish_id=dish_id,
            quantity=quantity,
        )

    finally:
        db.close()


# MCP Tool 5: View authenticated user's cart
@mcp.tool()
def view_cart(ctx: Context = None) -> dict:
    """
    View the authenticated user's current cart.

    Requires a valid Bearer token.
    Returns cart items, restaurant details and total amount.
    """

    db = SessionLocal()

    try:
        user = get_authenticated_user(
            ctx=ctx,
            db=db,
        )

        return view_cart_service(
            db=db,
            user=user,
        )

    finally:
        db.close()


# MCP Tool 6: Update quantity of an existing cart item
@mcp.tool()
def update_cart_item(
    dish_id: str,
    quantity: int,
    ctx: Context = None,
) -> dict:
    """
    Set the exact quantity of an existing dish in the
    authenticated user's cart.

    Unlike add_to_cart, this replaces the existing quantity
    instead of incrementing it.

    Requires a valid Bearer token.
    Quantity must be greater than zero.
    """

    db = SessionLocal()

    try:
        user = get_authenticated_user(
            ctx=ctx,
            db=db,
        )

        return update_cart_item_service(
            db=db,
            user=user,
            dish_id=dish_id,
            quantity=quantity,
        )

    finally:
        db.close()


# MCP Tool 7: Remove a dish from authenticated user's cart
@mcp.tool()
def remove_from_cart(
    dish_id: str,
    ctx: Context = None,
) -> dict:
    """
    Remove a specific dish completely from the
    authenticated user's cart.

    Requires a valid Bearer token.
    Only removes items belonging to the authenticated user.
    Does not affect other items in the cart.
    """

    db = SessionLocal()

    try:
        user = get_authenticated_user(
            ctx=ctx,
            db=db,
        )

        return remove_from_cart_service(
            db=db,
            user=user,
            dish_id=dish_id,
        )

    finally:
        db.close()


# MCP Tool 8: Preview order before confirmation
@mcp.tool()
def preview_order(ctx: Context = None) -> dict:
    """
    Generate an order preview for the authenticated user.

    Returns cart items, total amount, budget information
    and a temporary confirmation ID.

    Does NOT place the order.
    The confirmation ID expires after 10 minutes.
    """

    db = SessionLocal()

    try:
        user = get_authenticated_user(
            ctx=ctx,
            db=db,
        )

        return preview_order_service(
            db=db,
            user=user,
        )

    finally:
        db.close()


# MCP Tool 9: Place order after user confirmation
@mcp.tool()
def place_order(
    confirmation_id: str,
    confirm_large_order: bool = False,
    ctx: Context = None,
) -> dict:
    """
    Place an order using a valid confirmation ID
    generated by preview_order.

    Requires a valid Bearer token.

    For orders above ₹2,000, confirm_large_order must
    only be True after the user explicitly approves
    the displayed order total.

    Rejects expired, reused or invalid confirmation IDs.
    """

    db = SessionLocal()

    try:
        user = get_authenticated_user(
            ctx=ctx,
            db=db,
        )

        return place_order_service(
            db=db,
            user=user,
            confirmation_id=confirmation_id,
            confirm_large_order=confirm_large_order,
        )

    finally:
        db.close()


# MCP Tool 10: Track authenticated user's order
@mcp.tool()
def track_order(
    order_id: int,
    ctx: Context = None,
) -> dict:
    """
    Track an existing order belonging to the authenticated user.

    Requires a valid Bearer token.

    Returns order status, restaurant, items and total amount.
    Users can only track their own orders.
    """

    db = SessionLocal()

    try:
        user = get_authenticated_user(
            ctx=ctx,
            db=db,
        )

        return track_order_service(
            db=db,
            user=user,
            order_id=order_id,
        )

    finally:
        db.close()


# MCP Tool 11: Cancel authenticated user's order
@mcp.tool()
def cancel_order(
    order_id: int,
    ctx: Context = None,
) -> dict:
    """
    Cancel an existing order belonging to the authenticated user.

    Requires a valid Bearer token.

    Only orders in PLACED, ACCEPTED or PREPARING status
    can be cancelled.

    Users can only cancel their own orders.
    """

    db = SessionLocal()

    try:
        user = get_authenticated_user(
            ctx=ctx,
            db=db,
        )

        return cancel_order_service(
            db=db,
            order_id=order_id,
            user_id=user.id,
        )

    finally:
        db.close()


# Start the MCP server after registering all tools
if __name__ == "__main__":
    mcp.run(transport="streamable-http")
