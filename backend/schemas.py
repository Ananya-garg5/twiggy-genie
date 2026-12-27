
from typing import Literal

from pydantic import BaseModel, Field


class EvalTokenRequest(BaseModel):
    city: str = Field(min_length=1, max_length=100)

    diet: Literal[
        "veg",
        "jain",
        "eggetarian",
        "nonveg"
    ]

    allergens: list[str] = Field(default_factory=list)

    budget: float = Field(default=500.0, gt=0)

    address: str | None = None

class ProfileUpdateRequest(BaseModel):
    city: str = Field(min_length=1, max_length=100)

    diet: Literal[
        "veg",
        "jain",
        "eggetarian",
        "nonveg"
    ]

    allergens: list[str] = Field(default_factory=list)

    budget: float = Field(gt=0)

    address: str | None = None

class EvalTokenResponse(BaseModel):
    token: str
    token_type: str = "bearer"
    expires_in: int

class AddToCartRequest(BaseModel):
    dish_id: str = Field(min_length=1)
    quantity: int = Field(default=1, gt=0)
class OrderPreviewResponse(BaseModel):
    message: str
    confirmation_id: str
    restaurant: str
    items: list[dict]
    total: float
    profile_budget: float
    budget_exceeded: bool
    expires_in_minutes: int

class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1)
    confirm_large_order: bool = False