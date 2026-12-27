
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from backend.database import Base


class Restaurant(Base):
    __tablename__ = "restaurants"

    id = Column(String(10), primary_key=True)
    name = Column(String(255), nullable=False)
    city = Column(String(100), nullable=False)
    cuisine = Column(String(100), nullable=False)
    description = Column(Text)
    latitude = Column(Float)
    longitude = Column(Float)
    rating = Column(Float)
    open_hours = Column(String(100))
    is_open = Column(Boolean, default=True, nullable=False)
    price_band = Column(Integer)

    dishes = relationship(
        "Dish",
        back_populates="restaurant",
        cascade="all, delete-orphan"
    )


class Dish(Base):
    __tablename__ = "dishes"

    id = Column(String(10), primary_key=True)
    restaurant_id = Column(
        String(10),
        ForeignKey("restaurants.id"),
        nullable=False
    )
    name = Column(String(255), nullable=False)
    veg_type = Column(String(20), nullable=False)
    jain_friendly = Column(Boolean, default=False)
    spice_level = Column(Integer)
    allergens = Column(String(500))
    price = Column(Float, nullable=False)
    prep_minutes = Column(Integer)
    rating = Column(Float)

    restaurant = relationship(
        "Restaurant",
        back_populates="dishes"
    )


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)

    email = Column(String(255), unique=True, nullable=True)
    password_hash = Column(String(255), nullable=True)

    city = Column(String(100), nullable=False)
    diet = Column(String(20), nullable=False)

    allergens = Column(JSON, default=list, nullable=False)

    address = Column(Text, nullable=True)
    default_budget = Column(Float, default=500.0, nullable=False)


class AccessToken(Base):
    __tablename__ = "access_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False
    )

    token_hash = Column(
        String(64),
        unique=True,
        nullable=False,
        index=True
    )

    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    expires_at = Column(
        DateTime(timezone=True),
        nullable=False
    )

    revoked_at = Column(DateTime(timezone=True), nullable=True)


class Cart(Base):
    __tablename__ = "carts"

    __table_args__ = (
        UniqueConstraint("user_id", name="uq_carts_user_id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False
    )

    restaurant_id = Column(
        String(10),
        ForeignKey("restaurants.id"),
        nullable=False
    )

    items = relationship(
        "CartItem",
        back_populates="cart",
        cascade="all, delete-orphan"
    )


class CartItem(Base):
    __tablename__ = "cart_items"

    __table_args__ = (
        UniqueConstraint(
            "cart_id",
            "dish_id",
            name="uq_cart_dish"
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)

    cart_id = Column(
        Integer,
        ForeignKey("carts.id"),
        nullable=False
    )

    dish_id = Column(
        String(10),
        ForeignKey("dishes.id"),
        nullable=False
    )

    quantity = Column(Integer, default=1, nullable=False)

    cart = relationship(
        "Cart",
        back_populates="items"
    )

class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, autoincrement=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False
    )

    restaurant_id = Column(
        String(10),
        ForeignKey("restaurants.id"),
        nullable=False
    )

    status = Column(
        String(30),
        default="PLACED",
        nullable=False
    )

    total_amount = Column(Float, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    items = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan"
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, autoincrement=True)

    order_id = Column(
        Integer,
        ForeignKey("orders.id"),
        nullable=False
    )

    dish_id = Column(
        String(10),
        ForeignKey("dishes.id"),
        nullable=False
    )

    dish_name = Column(String(255), nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Float, nullable=False)

    order = relationship(
        "Order",
        back_populates="items"
    )
class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"

    id = Column(Integer, primary_key=True, autoincrement=True)

    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    confirmation_hash = Column(String(64), unique=True, nullable=False, index=True)

    total_amount = Column(Float, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    cart_snapshot = Column(JSON, nullable=False, default=list)