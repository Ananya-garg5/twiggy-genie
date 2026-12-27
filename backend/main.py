
import os
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import text
from sqlalchemy.orm import Session
from fastapi.middleware.cors import CORSMiddleware

from backend.database import get_db
from backend.models import User
from backend.chat import router as chat_router

from backend.schemas import (
    AddToCartRequest,
    PlaceOrderRequest,
    EvalTokenRequest,
    EvalTokenResponse,
    ProfileUpdateRequest,
)

from backend.auth import (
    generate_access_token,
    get_current_user,
    TOKEN_EXPIRY_HOURS,
)

from backend.services.restaurant_service import (
    search_restaurants,
    get_restaurant_menu,
)

from backend.services.cart_service import (
    add_to_cart,
    view_cart,
)

from backend.services.order_service import (
    preview_order,
    place_order,
    track_order,
)

from backend.services.order_simulator import advance_order_status
from backend.services.cancellation_service import cancel_order


app = FastAPI(
    title="Twiggy Genie API",
    description="Backend API for the Twiggy Genie food ordering application",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "FRONTEND_URL",
            "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)

security = HTTPBearer()


# -------------------- BASIC ENDPOINTS --------------------

@app.get("/")
def home():
    return {
        "message": "Welcome to Twiggy Genie!"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "project": "Twiggy Genie"
    }


@app.get("/db-health")
def database_health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))

    return {
        "status": "connected",
        "database": "twiggy_genie"
    }


# -------------------- AUTHENTICATION --------------------

@app.post("/api/eval/token", response_model=EvalTokenResponse)
def create_eval_token(
    request: EvalTokenRequest,
    db: Session = Depends(get_db)
):
    try:
        user = User(
            city=request.city.strip(),
            diet=request.diet,
            allergens=request.allergens,
            default_budget=request.budget,
            address=request.address
        )

        db.add(user)
        db.flush()

        token = generate_access_token(db, user.id)

        db.commit()

        return EvalTokenResponse(
            token=token,
            token_type="bearer",
            expires_in=TOKEN_EXPIRY_HOURS * 3600
        )

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not create evaluation token."
        )


def authenticate_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    return get_current_user(db, credentials.credentials)


# -------------------- USER PROFILE --------------------

@app.get("/api/me")
def get_profile(
    user: User = Depends(authenticate_user)
):
    return {
        "user_id": user.id,
        "city": user.city,
        "diet": user.diet,
        "allergens": user.allergens,
        "budget": user.default_budget,
        "address": user.address
    }


@app.put("/api/me")
def update_profile(
    request: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(authenticate_user)
):
    try:
        user.city = request.city.strip()
        user.diet = request.diet

        user.allergens = sorted({
            item.strip().lower()
            for item in request.allergens
            if item.strip()
        })

        user.default_budget = request.budget

        user.address = (
            request.address.strip()
            if request.address and request.address.strip()
            else None
        )

        db.commit()
        db.refresh(user)

        return {
            "message": "Profile updated successfully",
            "user_id": user.id,
            "city": user.city,
            "diet": user.diet,
            "allergens": user.allergens,
            "budget": user.default_budget,
            "address": user.address
        }

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not update profile."
        )


# -------------------- RESTAURANT ENDPOINTS --------------------

@app.get("/api/restaurants")
def get_restaurants(
    city: str,
    cuisine: str | None = None,
    min_rating: float | None = None,
    db: Session = Depends(get_db)
):
    restaurants = search_restaurants(
        db=db,
        city=city,
        cuisine=cuisine,
        min_rating=min_rating
    )

    return [
        {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "rating": restaurant.rating,
            "is_open": restaurant.is_open,
            "price_band": restaurant.price_band
        }
        for restaurant in restaurants
    ]


@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    db: Session = Depends(get_db)
):
    dishes = get_restaurant_menu(db, restaurant_id)

    return [
        {
            "id": dish.id,
            "restaurant_id": dish.restaurant_id,
            "name": dish.name,
            "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly,
            "spice_level": dish.spice_level,
            "allergens": dish.allergens.split(";") if dish.allergens else [],
            "price": dish.price,
            "prep_minutes": dish.prep_minutes,
            "rating": dish.rating
        }
        for dish in dishes
    ]


# -------------------- CART ENDPOINTS --------------------

@app.post("/api/cart/items")
def add_cart_item(
    request: AddToCartRequest,
    db: Session = Depends(get_db),
    user: User = Depends(authenticate_user)
):
    return add_to_cart(
        db=db,
        user=user,
        dish_id=request.dish_id,
        quantity=request.quantity
    )


@app.get("/api/cart")
def get_cart(
    db: Session = Depends(get_db),
    user: User = Depends(authenticate_user)
):
    return view_cart(
        db=db,
        user=user
    )


# -------------------- ORDER ENDPOINTS --------------------

@app.post("/api/orders/preview")
def create_order_preview(
    db: Session = Depends(get_db),
    user: User = Depends(authenticate_user)
):
    return preview_order(
        db=db,
        user=user
    )


@app.post("/api/orders/place")
def create_order(
    request: PlaceOrderRequest,
    db: Session = Depends(get_db),
    user: User = Depends(authenticate_user)
):
    return place_order(
        db=db,
        user=user,
        confirmation_id=request.confirmation_id,
        confirm_large_order=request.confirm_large_order
    )


@app.get("/api/orders/{order_id}")
def get_order_status(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(authenticate_user)
):
    return track_order(
        db=db,
        user=user,
        order_id=order_id
    )


@app.post("/api/orders/{order_id}/advance")
def advance_order(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(authenticate_user)
):
    return advance_order_status(
        db=db,
        order_id=order_id,
        user_id=user.id
    )


@app.post("/api/orders/{order_id}/cancel")
def cancel_existing_order(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(authenticate_user)
):
    return cancel_order(
        db=db,
        order_id=order_id,
        user_id=user.id
    )
