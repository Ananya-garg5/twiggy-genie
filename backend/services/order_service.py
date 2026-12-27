
import hashlib
import secrets

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.models import (
    Cart,
    CartItem,
    Dish,
    Restaurant,
    Order,
    OrderItem,
    OrderConfirmation,
)

from backend.services.guardrails import validate_dish_for_user


CONFIRMATION_EXPIRY_MINUTES = 10
LARGE_ORDER_THRESHOLD = 2000


def preview_order(db: Session, user):
    # 1. Find the user's cart
    cart = db.query(Cart).filter(
        Cart.user_id == user.id
    ).first()

    if cart is None:
        raise HTTPException(400, "Your cart is empty.")

    # 2. Fetch cart items
    cart_items = db.query(CartItem, Dish).join(
        Dish, CartItem.dish_id == Dish.id
    ).filter(
        CartItem.cart_id == cart.id
    ).all()

    if not cart_items:
        raise HTTPException(400, "Your cart is empty.")

    # 3. Find the restaurant
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == cart.restaurant_id
    ).first()

    if restaurant is None:
        raise HTTPException(404, "Restaurant not found.")

    if not restaurant.is_open:
        raise HTTPException(400, "Restaurant is currently closed.")

    # 4. Validate every dish
    for item, dish in cart_items:
        validate_dish_for_user(user, dish, restaurant)

    # 5. Calculate total
    total = sum(
        dish.price * item.quantity
        for item, dish in cart_items
    )

    # 6. Save exact cart contents as a snapshot
    cart_snapshot = [
        {
            "dish_id": dish.id,
            "quantity": item.quantity
        }
        for item, dish in cart_items
    ]

    # 7. Generate a secure confirmation ID
    confirmation_id = secrets.token_urlsafe(32)

    confirmation_hash = hashlib.sha256(
        confirmation_id.encode("utf-8")
    ).hexdigest()

    now = datetime.now(timezone.utc)

    confirmation = OrderConfirmation(
        user_id=user.id,
        confirmation_hash=confirmation_hash,
        total_amount=total,
        cart_snapshot=cart_snapshot,
        created_at=now,
        expires_at=now + timedelta(
            minutes=CONFIRMATION_EXPIRY_MINUTES
        )
    )

    db.add(confirmation)
    db.commit()

    return {
        "message": "Please review your order before confirming.",
        "confirmation_id": confirmation_id,
        "restaurant": restaurant.name,
        "items": [
            {
                "dish_id": dish.id,
                "dish_name": dish.name,
                "quantity": item.quantity,
                "unit_price": dish.price,
                "item_total": round(
                    dish.price * item.quantity, 2
                )
            }
            for item, dish in cart_items
        ],
        "total": round(total, 2),
        "profile_budget": user.default_budget,
        "budget_exceeded": total > user.default_budget,
        "additional_confirmation_required": total > LARGE_ORDER_THRESHOLD,
        "expires_in_minutes": CONFIRMATION_EXPIRY_MINUTES
    }


def place_order(
    db: Session,
    user,
    confirmation_id: str,
    confirm_large_order: bool = False
):

    try:
        # 1. Hash the confirmation ID
        confirmation_hash = hashlib.sha256(
            confirmation_id.encode("utf-8")
        ).hexdigest()

        # 2. Find confirmation belonging to this user
        confirmation = db.query(OrderConfirmation).filter(
            OrderConfirmation.confirmation_hash == confirmation_hash,
            OrderConfirmation.user_id == user.id
        ).with_for_update().first()

        if confirmation is None:
            raise HTTPException(400, "Invalid confirmation ID.")

        # 3. Check expiry
        if confirmation.expires_at <= datetime.now(timezone.utc):
            raise HTTPException(400, "Confirmation ID has expired.")

        # 4. Check whether already used
        if confirmation.used_at is not None:
            raise HTTPException(400, "Confirmation ID has already been used.")

        # 5. Retrieve current cart
        cart = db.query(Cart).filter(
            Cart.user_id == user.id
        ).with_for_update().first()

        if cart is None:
            raise HTTPException(400, "Your cart is empty.")

        cart_items = db.query(CartItem, Dish).join(
            Dish, CartItem.dish_id == Dish.id
        ).filter(
            CartItem.cart_id == cart.id
        ).all()

        if not cart_items:
            raise HTTPException(400, "Your cart is empty.")

        # 6. Build current cart snapshot
        current_snapshot = [
            {
                "dish_id": dish.id,
                "quantity": item.quantity
            }
            for item, dish in cart_items
        ]

        # 7. Compare exact cart contents
        if sorted(current_snapshot, key=lambda x: x["dish_id"]) != sorted(
            confirmation.cart_snapshot,
            key=lambda x: x["dish_id"]
        ):
            raise HTTPException(
                400,
                "Your cart has changed. Please preview your order again."
            )

        # 8. Recalculate total
        total = sum(
            dish.price * item.quantity
            for item, dish in cart_items
        )

        if round(total, 2) != round(confirmation.total_amount, 2):
            raise HTTPException(
                400,
                "Your cart total has changed. Please preview your order again."
            )

        # 9. Find restaurant
        restaurant = db.query(Restaurant).filter(
            Restaurant.id == cart.restaurant_id
        ).first()

        if restaurant is None:
            raise HTTPException(404, "Restaurant not found.")

        # 10. Recheck restaurant and dietary restrictions
        for item, dish in cart_items:
            validate_dish_for_user(user, dish, restaurant)

        # 11. Require explicit additional confirmation above ₹2,000
        if total > LARGE_ORDER_THRESHOLD and not confirm_large_order:
            raise HTTPException(
                400,
                "Order exceeds ₹2,000. Please explicitly confirm this order."
            )

        # 12. Create order
        order = Order(
            user_id=user.id,
            restaurant_id=restaurant.id,
            status="PLACED",
            total_amount=total
        )

        db.add(order)
        db.flush()

        # 13. Save order item snapshots
        for item, dish in cart_items:
            order_item = OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name=dish.name,
                quantity=item.quantity,
                unit_price=dish.price
            )

            db.add(order_item)

        # 14. Mark confirmation as used
        confirmation.used_at = datetime.now(timezone.utc)

        # 15. Clear the cart
        db.delete(cart)

        db.commit()

        return {
            "message": "Order placed successfully!",
            "order_id": order.id,
            "status": order.status,
            "restaurant": restaurant.name,
            "total_amount": round(total, 2)
        }

    except Exception:
        db.rollback()
        raise


def track_order(db: Session, user, order_id: int):

    # Find the order belonging to this user
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == user.id
    ).first()

    if order is None:
        raise HTTPException(404, "Order not found.")

    # Get restaurant details
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == order.restaurant_id
    ).first()

    # Get ordered items
    order_items = db.query(OrderItem).filter(
        OrderItem.order_id == order.id
    ).all()

    return {
        "order_id": order.id,
        "status": order.status,
        "restaurant": restaurant.name if restaurant else None,
        "items": [
            {
                "dish_id": item.dish_id,
                "dish_name": item.dish_name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "item_total": round(
                    item.quantity * item.unit_price, 2
                )
            }
            for item in order_items
        ],
        "total_amount": round(order.total_amount, 2),
        "created_at": order.created_at.isoformat()
    }
