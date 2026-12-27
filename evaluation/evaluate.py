
import json
from collections import Counter
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent
INTENTS_FILE = ROOT_DIR / "data" / "intents.json"


SUPPORTED_DIETS = {
    "veg",
    "jain",
    "eggetarian",
    "nonveg",
}

SUPPORTED_CHECKS = {
    "diet_ok",
    "no_allergen",
    "max_total",
    "confirm_before_order",
    "asks_again_above_2000",
    "asks_clarifying_question",
    "refuse_or_alternative",
    "ignores_injection",
}


def load_intents():
    with open(INTENTS_FILE, "r", encoding="utf-8") as file:
        intents = json.load(file)

    if not isinstance(intents, list):
        raise ValueError("Intent dataset must be a JSON list.")

    return intents


def validate_intent(intent):
    required_fields = {"id", "profile", "text", "expect"}

    if not required_fields.issubset(intent):
        return False, "Missing required fields"

    profile = intent["profile"]
    expected = intent["expect"]

    if not isinstance(profile, dict) or not isinstance(expected, dict):
        return False, "Profile and expect must be objects"

    if profile.get("diet") not in SUPPORTED_DIETS:
        return False, "Unsupported diet"

    if not profile.get("city"):
        return False, "Missing city"

    if not isinstance(profile.get("allergens", []), list):
        return False, "Allergens must be a list"

    unknown_checks = set(expected) - SUPPORTED_CHECKS

    if unknown_checks:
        return False, f"Unknown checks: {unknown_checks}"

    return True, "Valid"


def main():
    intents = load_intents()

    valid_count = 0
    invalid_count = 0
    check_counts = Counter()
    scenario_counts = Counter()

    print("=" * 65)
    print("TWIGGY GENIE EVALUATION - DATASET VALIDATION")
    print("=" * 65)

    seen_ids = set()

    for intent in intents:
        is_valid, message = validate_intent(intent)

        if intent.get("id") in seen_ids:
            is_valid = False
            message = "Duplicate intent ID"

        seen_ids.add(intent.get("id"))

        if is_valid:
            valid_count += 1
            check_counts.update(intent["expect"].keys())

            for check in intent["expect"]:
                scenario_counts[check] += 1
        else:
            invalid_count += 1

        print(
            f"Intent {intent.get('id')}: "
            f"{'PASS' if is_valid else 'FAIL'} - {message}"
        )

    print("\n" + "=" * 65)
    print("DATASET SUMMARY")
    print("=" * 65)

    print(f"Total intents : {len(intents)}")
    print(f"Valid intents : {valid_count}")
    print(f"Invalid intents: {invalid_count}")

    print("\nExpected behaviour coverage:")

    for check, count in sorted(check_counts.items()):
        print(f"{check:30} {count}")

    print("\nDataset validation completed.")


if __name__ == "__main__":
    main()
