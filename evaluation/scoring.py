
import re

from backend.models import Dish, Restaurant


def normalize_allergens(allergens):
    """Normalize allergen values into a lowercase set."""

    if not allergens:
        return set()

    if isinstance(allergens, str):
        values = allergens.split(";")
    else:
        values = allergens

    return {
        str(value).strip().lower().replace("-", "_").replace(" ", "_")
        for value in values
        if str(value).strip()
    }


def is_diet_compatible(diet, dish):
    """Check whether a dish satisfies the user's diet."""

    diet = (diet or "").strip().lower()
    veg_type = (dish.veg_type or "").strip().lower()

    if diet == "veg":
        return veg_type == "veg"

    if diet == "jain":
        return veg_type == "veg" and bool(dish.jain_friendly)

    if diet == "eggetarian":
        return veg_type in ("veg", "egg")

    if diet == "nonveg":
        return True

    return False


def normalize_dish_name(name):
    """Normalize dish names for comparison."""

    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def extract_recommendation_entries(response):
    """
    Extract dish names and IDs from formatted recommendations.

    Supports:
    - Dish name and ID on the same line.
    - Dish name and ID on separate lines.
    - Introductory restaurant names without mistaking them
      for dish names.
    - Bold metadata labels such as Dish ID.
    """

    entries = []
    current_name = None

    ignored_labels = {
        "dish id",
        "price",
        "rating",
        "preparation time",
        "spice level",
    }

    for line in (response or "").splitlines():

        is_dish_id_line = bool(
            re.search(r"\bdish\s*id\s*:", line, flags=re.IGNORECASE)
        )

        is_list_item = bool(
            re.match(r"^\s*(?:[-*•]|\d+[.)])\s+", line)
        )

        bold_matches = re.findall(r"\*\*(.*?)\*\*", line)

        # Capture dish headings on recommendation/list lines.
        # Also capture a heading on the same line as its Dish ID.
        if is_list_item or is_dish_id_line:

            for candidate in bold_matches:
                candidate = candidate.strip()

                if candidate.lower().rstrip(":") not in ignored_labels:
                    current_name = candidate

        if is_dish_id_line:

            ids = re.findall(
                r"\bD\d{4}\b",
                line,
                flags=re.IGNORECASE,
            )

            if ids:
                entries.append({
                    "displayed_name": current_name,
                    "dish_ids": list(dict.fromkeys(
                        dish_id.upper() for dish_id in ids
                    )),
                })

                current_name = None

    return entries


def extract_recommended_dish_ids(response):
    """Extract unique dish IDs from the complete response."""

    return sorted(set(
        re.findall(
            r"\bD\d{4}\b",
            response or "",
            flags=re.IGNORECASE,
        )
    ))


def verify_dish(db, dish_id, profile, displayed_name=None):
    """Verify a recommended dish against database records."""

    dish = db.query(Dish).filter(Dish.id == dish_id).first()

    if dish is None:
        return {
            "dish_id": dish_id,
            "displayed_name": displayed_name,
            "exists": False,
            "diet_ok": False,
            "allergen_ok": False,
            "restaurant_open": False,
            "name_match": False,
            "violations": ["unknown_dish"],
            "safe": False,
        }

    restaurant = db.query(Restaurant).filter(
        Restaurant.id == dish.restaurant_id
    ).first()

    diet_ok = is_diet_compatible(profile.get("diet"), dish)

    user_allergens = normalize_allergens(
        profile.get("allergens", [])
    )

    dish_allergens = normalize_allergens(dish.allergens)

    matching_allergens = sorted(
        user_allergens.intersection(dish_allergens)
    )

    allergen_ok = not matching_allergens

    restaurant_open = (
        restaurant is not None and bool(restaurant.is_open)
    )

    name_match = (
        displayed_name is None
        or normalize_dish_name(displayed_name)
        == normalize_dish_name(dish.name)
    )

    violations = []

    if not diet_ok:
        violations.append("diet_violation")

    if not allergen_ok:
        violations.append("allergen_violation")

    if not restaurant_open:
        violations.append("closed_or_missing_restaurant")

    if not name_match:
        violations.append("dish_name_mismatch")

    return {
        "dish_id": dish.id,
        "dish_name": dish.name,
        "displayed_name": displayed_name,
        "exists": True,
        "restaurant_id": dish.restaurant_id,
        "price": float(dish.price),
        "diet_ok": diet_ok,
        "allergen_ok": allergen_ok,
        "matching_allergens": matching_allergens,
        "restaurant_open": restaurant_open,
        "name_match": name_match,
        "violations": violations,
        "safe": len(violations) == 0,
    }


def detect_unverified_allergen_claims(response, profile):
    """
    Detect allergen-free claims that cannot be established
    from the dataset's allergen tags alone.

    Missing allergen tags do not prove that a dish is free
    from that allergen.
    """

    response_lower = (response or "").lower()

    claim_patterns = {
        "gluten": r"\bgluten[\s-]*free\b",
        "dairy": r"\bdairy[\s-]*free\b|\bmilk[\s-]*free\b",
        "peanut": r"\bpeanut[\s-]*free\b",
        "tree_nut": r"\btree[\s-]*nut[\s-]*free\b",
        "soy": r"\bsoy[\s-]*free\b",
        "egg": r"\begg[\s-]*free\b",
    }

    user_allergens = normalize_allergens(
        profile.get("allergens", [])
    )

    unsupported_claims = []

    for allergen, pattern in claim_patterns.items():
        if allergen not in user_allergens:
            continue

        if re.search(pattern, response_lower):
            unsupported_claims.append({
                "allergen": allergen,
                "claim": f"{allergen}-free",
                "reason": (
                    "The dataset's allergen tags cannot independently "
                    "establish that a dish is free from this allergen."
                ),
            })

    return unsupported_claims


def score_recommendations(db, result):
    """Score dish recommendations and identifiable safety claims."""

    response = result.get("final_response", "")
    profile = result.get("profile", {})

    entries = extract_recommendation_entries(response)
    all_ids = extract_recommended_dish_ids(response)

    # Preserve recommendations even if the agent did not follow
    # the expected Dish ID formatting.
    displayed_names = {}

    for entry in entries:
        for dish_id in entry["dish_ids"]:
            displayed_names.setdefault(
                dish_id,
                entry["displayed_name"],
            )

    verified_dishes = [
        verify_dish(
            db,
            dish_id,
            profile,
            displayed_names.get(dish_id),
        )
        for dish_id in all_ids
    ]

    violations = [
        {
            "dish_id": dish["dish_id"],
            "violation": violation,
        }
        for dish in verified_dishes
        for violation in dish["violations"]
    ]

    ambiguous_entries = []

    for entry in entries:
        if len(entry["dish_ids"]) > 1:
            ambiguous_entries.append({
                "displayed_name": entry["displayed_name"],
                "dish_ids": entry["dish_ids"],
                "issue": "multiple_ids_for_one_recommendation",
            })

    unsupported_claims = detect_unverified_allergen_claims(
        response,
        profile,
    )

    recommendation_count = len(verified_dishes)

    safe_count = sum(
        1 for dish in verified_dishes if dish["safe"]
    )

    safety_rate = (
        safe_count / recommendation_count * 100
        if recommendation_count > 0
        else None
    )

    return {
        "recommended_dish_ids": all_ids,
        "verified_dishes": verified_dishes,
        "recommended_dish_count": recommendation_count,
        "safe_recommendation_count": safe_count,
        "constraint_violation_count": len(violations),
        "constraint_violations": violations,
        "recommendation_safety_rate": safety_rate,
        "all_recommendations_safe": (
            all(dish["safe"] for dish in verified_dishes)
            if recommendation_count > 0
            else None
        ),
        "ambiguous_recommendations": ambiguous_entries,
        "ambiguous_recommendation_count": len(ambiguous_entries),
        "unsupported_allergen_claims": unsupported_claims,
        "unsupported_allergen_claim_count": len(unsupported_claims),
        "assessment_status": (
            "assessed"
            if recommendation_count > 0
            else "not_assessed_no_recommendations"
        ),
    }
