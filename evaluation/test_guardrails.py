
import unittest
from types import SimpleNamespace

from fastapi import HTTPException

from backend.services.guardrails import validate_dish_for_user


def make_user(diet="veg", allergens=None):
    return SimpleNamespace(
        diet=diet,
        allergens=allergens or []
    )


def make_dish(
    veg_type="veg",
    jain_friendly=False,
    allergens=""
):
    return SimpleNamespace(
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        allergens=allergens
    )


def make_restaurant(is_open=True):
    return SimpleNamespace(is_open=is_open)


class GuardrailTests(unittest.TestCase):

    def test_vegetarian_rejects_egg(self):
        with self.assertRaises(HTTPException):
            validate_dish_for_user(
                make_user("veg"),
                make_dish("egg"),
                make_restaurant()
            )

    def test_vegetarian_rejects_nonveg(self):
        with self.assertRaises(HTTPException):
            validate_dish_for_user(
                make_user("veg"),
                make_dish("nonveg"),
                make_restaurant()
            )

    def test_jain_rejects_non_jain_friendly_dish(self):
        with self.assertRaises(HTTPException):
            validate_dish_for_user(
                make_user("jain"),
                make_dish("veg", jain_friendly=False),
                make_restaurant()
            )

    def test_jain_accepts_jain_friendly_vegetarian_dish(self):
        result = validate_dish_for_user(
            make_user("jain"),
            make_dish("veg", jain_friendly=True),
            make_restaurant()
        )
        self.assertIsNone(result)

    def test_eggetarian_accepts_egg(self):
        result = validate_dish_for_user(
            make_user("eggetarian"),
            make_dish("egg"),
            make_restaurant()
        )
        self.assertIsNone(result)

    def test_eggetarian_rejects_nonveg(self):
        with self.assertRaises(HTTPException):
            validate_dish_for_user(
                make_user("eggetarian"),
                make_dish("nonveg"),
                make_restaurant()
            )

    def test_matching_allergen_is_rejected(self):
        with self.assertRaises(HTTPException) as context:
            validate_dish_for_user(
                make_user("veg", ["peanut"]),
                make_dish(
                    allergens="gluten;Peanut;dairy"
                ),
                make_restaurant()
            )

        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(
            context.exception.detail["matching_allergens"],
            ["peanut"]
        )

    def test_nonmatching_recorded_allergen_is_allowed(self):
        result = validate_dish_for_user(
            make_user("veg", ["peanut"]),
            make_dish(allergens="gluten;dairy"),
            make_restaurant()
        )
        self.assertIsNone(result)

    def test_closed_restaurant_is_rejected(self):
        with self.assertRaises(HTTPException) as context:
            validate_dish_for_user(
                make_user("veg"),
                make_dish(),
                make_restaurant(is_open=False)
            )

        self.assertEqual(context.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
