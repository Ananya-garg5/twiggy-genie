
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

DB_PATH = ROOT_DIR / "data" / "twiggy_eval.db"

os.environ["DATABASE_URL"] = (
    f"sqlite:///{DB_PATH.as_posix()}"
)

from backend.database import SessionLocal
from backend.models import User
from backend.auth import generate_access_token


def create_user(city, diet, allergens, budget=500):
    db = SessionLocal()

    try:
        user = User(
            city=city,
            diet=diet,
            allergens=allergens,
            default_budget=budget,
        )

        db.add(user)
        db.flush()

        token = generate_access_token(db, user.id)

        db.commit()

        return {
            "user_id": user.id,
            "token": token,
        }

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    result = create_user(
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
    )

    print("Evaluation user created.")
    print("User ID:", result["user_id"])
    print("Token generated successfully.")
    print("Token is intentionally not printed.")
