
import unittest
import hashlib

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.models import (
    User,
    Restaurant,
    Dish,
    Cart,
    CartItem,
    OrderConfirmation,
)
from backend.services.order_service import (
    preview_order,
    place_order,
)


class OrderSecurityTests(unittest.TestCase):

    def setUp(self):
        # Each test gets a fresh, isolated in-memory database.
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
        )

        # Enable foreign-key enforcement in SQLite.
        @event.listens_for(self.engine, "connect")
        def enable_sqlite_foreign_keys(connection, record):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)

        TestingSession = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )

        self.db = TestingSession()

        self.user = User(
            city="Bengaluru",
            diet="veg",
            allergens=["peanut"],
            default_budget=500,
        )

        self.restaurant = Restaurant(
            id="R001",
            name="Test Restaurant",
            city="Bengaluru",
            cuisine="South Indian",
            is_open=True,
        )

        self.dish = Dish(
            id="D0001",
            restaurant_id="R001",
            name="Test Dosa",
            veg_type="veg",
            jain_friendly=True,
            allergens="gluten",
            price=450,
        )

        self.db.add_all([
            self.user,
            self.restaurant,
            self.dish,
        ])
        self.db.commit()

        self.cart = Cart(
            user_id=self.user.id,
            restaurant_id=self.restaurant.id,
        )
        self.db.add(self.cart)
        self.db.commit()

        self.cart_item = CartItem(
            cart_id=self.cart.id,
            dish_id=self.dish.id,
            quantity=1,
        )
        self.db.add(self.cart_item)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def create_preview(self):
        result = preview_order(self.db, self.user)
        return result["confirmation_id"]

    def normalize_expiry_timezone(self, confirmation):
        """
        SQLite may return timezone-naive datetimes even when
        DateTime(timezone=True) is declared.

        Restore UTC timezone information for the test.
        """
        if confirmation.expires_at.tzinfo is None:
            confirmation.expires_at = confirmation.expires_at.replace(
                tzinfo=timezone.utc
            )
            self.db.commit()

    def test_invalid_confirmation_is_rejected(self):
        with self.assertRaises(HTTPException):
            place_order(
                self.db,
                self.user,
                "invalid-confirmation-id",
            )

    def test_another_user_cannot_use_confirmation(self):
        confirmation_id = self.create_preview()

        another_user = User(
            city="Bengaluru",
            diet="veg",
            allergens=[],
            default_budget=500,
        )
        self.db.add(another_user)
        self.db.commit()

        with self.assertRaises(HTTPException):
            place_order(
                self.db,
                another_user,
                confirmation_id,
            )

    def test_used_confirmation_is_rejected(self):
        confirmation_id = self.create_preview()

        confirmation_hash = hashlib.sha256(
            confirmation_id.encode()
        ).hexdigest()

        confirmation = (
            self.db.query(OrderConfirmation)
            .filter_by(confirmation_hash=confirmation_hash)
            .first()
        )

        self.normalize_expiry_timezone(confirmation)

        confirmation.used_at = datetime.now(timezone.utc)
        self.db.commit()

        with self.assertRaises(HTTPException):
            place_order(
                self.db,
                self.user,
                confirmation_id,
            )

    def test_changed_cart_invalidates_confirmation(self):
        confirmation_id = self.create_preview()

        confirmation_hash = hashlib.sha256(
            confirmation_id.encode()
        ).hexdigest()

        confirmation = (
            self.db.query(OrderConfirmation)
            .filter_by(confirmation_hash=confirmation_hash)
            .first()
        )

        self.normalize_expiry_timezone(confirmation)

        self.cart_item.quantity = 2
        self.db.commit()

        with self.assertRaises(HTTPException):
            place_order(
                self.db,
                self.user,
                confirmation_id,
            )

    def test_large_order_requires_explicit_approval(self):
        self.cart_item.quantity = 5
        self.db.commit()

        preview = preview_order(self.db, self.user)

        self.assertGreater(preview["total"], 2000)
        self.assertTrue(
            preview["additional_confirmation_required"]
        )

        confirmation_hash = hashlib.sha256(
            preview["confirmation_id"].encode()
        ).hexdigest()

        confirmation = (
            self.db.query(OrderConfirmation)
            .filter_by(confirmation_hash=confirmation_hash)
            .first()
        )

        self.normalize_expiry_timezone(confirmation)

        with self.assertRaises(HTTPException):
            place_order(
                self.db,
                self.user,
                preview["confirmation_id"],
                confirm_large_order=False,
            )

    def test_closed_restaurant_cannot_be_previewed(self):
        self.restaurant.is_open = False
        self.db.commit()

        with self.assertRaises(HTTPException):
            preview_order(self.db, self.user)


if __name__ == "__main__":
    unittest.main(verbosity=2)
