
from fastapi import HTTPException, status


def validate_dish_for_user(user, dish, restaurant):
    """
    Validate whether a dish can be added to a user's cart.
    """

    # 1. Check whether the restaurant is accepting orders
    if not restaurant.is_open:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This restaurant is currently closed."
        )

    # 2. Check dietary restrictions
    if user.diet == "veg":
        if dish.veg_type != "veg":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This dish does not meet your vegetarian preference."
            )

    elif user.diet == "jain":
        if dish.veg_type != "veg" or not dish.jain_friendly:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This dish is not suitable for a Jain diet."
            )

    elif user.diet == "eggetarian":
        if dish.veg_type not in ["veg", "egg"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This dish does not meet your eggetarian preference."
            )

    # 3. Check allergens
    user_allergens = {
        allergen.strip().lower()
        for allergen in (user.allergens or [])
    }

    dish_allergens = {
        allergen.strip().lower()
        for allergen in (dish.allergens or "").split(";")
        if allergen.strip()
    }

    matching_allergens = user_allergens.intersection(dish_allergens)

    if matching_allergens:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "This dish contains allergens in your profile.",
                "matching_allergens": sorted(matching_allergens)
            }
        )
