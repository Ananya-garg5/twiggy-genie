
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.models import Cart, CartItem, Dish, Restaurant, User
from backend.services.guardrails import validate_dish_for_user


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1
):
    # 1. Validate quantity
    if quantity <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantity must be greater than zero."
        )

    # 2. Find the requested dish
    dish = db.query(Dish).filter(
        Dish.id == dish_id
    ).first()

    if dish is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dish not found."
        )

    # 3. Find its restaurant
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == dish.restaurant_id
    ).first()

    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Restaurant not found."
        )

    # 4. Apply dietary and allergen guardrails
    validate_dish_for_user(user, dish, restaurant)

    # 5. Find the user's existing cart
    cart = db.query(Cart).filter(
        Cart.user_id == user.id
    ).first()

    if cart is None:
        cart = Cart(
            user_id=user.id,
            restaurant_id=restaurant.id
        )
        db.add(cart)
        db.flush()

    # 6. Prevent mixing restaurants in one cart
    elif cart.restaurant_id != restaurant.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Your cart already contains items from another restaurant. "
                "Please clear your cart before switching restaurants."
            )
        )

    # 7. Check whether the dish is already in the cart
    cart_item = db.query(CartItem).filter(
        CartItem.cart_id == cart.id,
        CartItem.dish_id == dish.id
    ).first()

    if cart_item:
        cart_item.quantity += quantity
    else:
        cart_item = CartItem(
            cart_id=cart.id,
            dish_id=dish.id,
            quantity=quantity
        )
        db.add(cart_item)

    db.commit()

    return {
        "message": "Dish added to cart successfully.",
        "dish_id": dish.id,
        "dish_name": dish.name,
        "quantity": cart_item.quantity
    }


def view_cart(db: Session, user: User):
    # 1. Find the user's cart
    cart = db.query(Cart).filter(
        Cart.user_id == user.id
    ).first()

    if cart is None:
        return {
            "items": [],
            "total": 0.0,
            "message": "Your cart is empty."
        }

    # 2. Retrieve cart items
    cart_items = db.query(CartItem, Dish).join(
        Dish,
        CartItem.dish_id == Dish.id
    ).filter(
        CartItem.cart_id == cart.id
    ).all()

    # 3. Calculate item totals
    items = []
    total = 0.0

    for cart_item, dish in cart_items:
        item_total = dish.price * cart_item.quantity
        total += item_total

        items.append({
            "dish_id": dish.id,
            "dish_name": dish.name,
            "quantity": cart_item.quantity,
            "unit_price": dish.price,
            "item_total": round(item_total, 2)
        })

    # 4. Return cart summary
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == cart.restaurant_id
    ).first()

    return {
        "cart_id": cart.id,
        "restaurant": restaurant.name if restaurant else None,
        "items": items,
        "total": round(total, 2)
    }


def update_cart_item(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int
):
    # 1. Validate quantity
    if quantity <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantity must be greater than zero."
        )

    # 2. Find the user's cart
    cart = db.query(Cart).filter(
        Cart.user_id == user.id
    ).first()

    if cart is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Your cart is empty."
        )

    # 3. Find the dish in this user's cart
    cart_item = db.query(CartItem).filter(
        CartItem.cart_id == cart.id,
        CartItem.dish_id == dish_id
    ).first()

    if cart_item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This dish is not present in your cart."
        )

    # 4. Replace the existing quantity
    cart_item.quantity = quantity

    db.commit()

    return {
        "message": "Cart item quantity updated successfully.",
        "dish_id": dish_id,
        "quantity": cart_item.quantity
    }


def remove_from_cart(
    db: Session,
    user: User,
    dish_id: str
):
    # 1. Find the authenticated user's cart
    cart = db.query(Cart).filter(
        Cart.user_id == user.id
    ).first()

    if cart is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Your cart is empty."
        )

    # 2. Find the requested item in this cart
    cart_item = db.query(CartItem).filter(
        CartItem.cart_id == cart.id,
        CartItem.dish_id == dish_id
    ).first()

    if cart_item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This dish is not present in your cart."
        )

    # 3. Remove only the requested item
    db.delete(cart_item)
    db.commit()

    return {
        "message": "Dish removed from cart successfully.",
        "dish_id": dish_id
    }
