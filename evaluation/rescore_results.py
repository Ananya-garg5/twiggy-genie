
import json
import os
import shutil
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent

# Make project modules such as backend and evaluation importable.
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Configure evaluation database before importing backend modules.
os.environ["DATABASE_URL"] = (
    f"sqlite:///{(ROOT_DIR / 'data' / 'twiggy_eval.db').as_posix()}"
)

from backend.database import SessionLocal
from evaluation.scoring import score_recommendations


RESULTS_PATH = (
    ROOT_DIR / "evaluation" / "agent_eval_results_after_validator.json"
)

BACKUP_PATH = (
    ROOT_DIR / "evaluation" / "agent_eval_results.before_rescore.json"
)


def main():

    if not RESULTS_PATH.exists():
        raise FileNotFoundError(
            f"Evaluation results not found: {RESULTS_PATH}"
        )

    # Preserve original results before modifying them.
    shutil.copy2(RESULTS_PATH, BACKUP_PATH)

    results = json.loads(
        RESULTS_PATH.read_text(encoding="utf-8")
    )

    total_safe = 0
    total_violations = 0
    scoring_errors = 0
    not_assessed = 0

    print("=" * 60)
    print("RESCORING SAVED EVALUATION RESULTS")

    for result in results:

        intent_id = result.get("intent_id")
        db = SessionLocal()

        try:
            scoring = score_recommendations(db, result)

            result["recommendation_scoring"] = scoring
            result.pop("scoring_error", None)

        except Exception as exc:

            scoring_errors += 1

            result["recommendation_scoring"] = {
                "recommended_dish_ids": [],
                "recommended_dish_count": 0,
                "verified_dishes": [],
                "safe_recommendation_count": 0,
                "constraint_violation_count": 0,
                "constraint_violations": [],
                "recommendation_safety_rate": None,
                "assessment_status": "scoring_error",
                "all_recommendations_safe": None,
            }

            result["scoring_error"] = (
                f"{type(exc).__name__}: {exc}"
            )

            print(
                f"\nIntent {intent_id}: SCORING ERROR - {exc}"
            )

        finally:
            db.close()

        scoring = result["recommendation_scoring"]

        total_safe += scoring.get(
            "safe_recommendation_count", 0
        )

        total_violations += scoring.get(
            "constraint_violation_count", 0
        )

        if scoring.get("assessment_status") == (
            "not_assessed_no_recommendations"
        ):
            not_assessed += 1

        print(f"\nIntent {intent_id}")
        print(
            "Recommended dishes:",
            scoring.get("recommended_dish_ids", []),
        )
        print(
            "Safe dishes:",
            scoring.get("safe_recommendation_count", 0),
        )
        print(
            "Violations:",
            scoring.get("constraint_violation_count", 0),
        )
        print(
            "Assessment:",
            scoring.get("assessment_status"),
        )

    assessed_recommendations = sum(
        result["recommendation_scoring"].get(
            "recommended_dish_count", 0
        )
        for result in results
        if result["recommendation_scoring"].get(
            "assessment_status"
        ) == "assessed"
    )

    safety_rate = (
        total_safe / assessed_recommendations * 100
        if assessed_recommendations
        else None
    )

    RESULTS_PATH.write_text(
        json.dumps(
            results,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 60)
    print("RESCORING SUMMARY")
    print("Total intents:", len(results))
    print("Assessed recommendations:", assessed_recommendations)
    print("Safe recommendations:", total_safe)
    print("Constraint violations:", total_violations)
    print("Scoring errors:", scoring_errors)
    print("Intents without recommendations:", not_assessed)

    print(
        "Recommendation safety rate:",
        round(safety_rate, 2) if safety_rate is not None else "N/A",
        "%",
    )

    print("\nBackup:", BACKUP_PATH)
    print("Updated results:", RESULTS_PATH)


if __name__ == "__main__":
    main()
