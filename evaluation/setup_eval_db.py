
import os
import sys
from pathlib import Path

# Add project root to Python import path.
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

DB_PATH = ROOT_DIR / "data" / "twiggy_eval.db"

os.environ["DB_USER"] = ""
os.environ["DB_PASSWORD"] = ""
os.environ["DB_HOST"] = ""
os.environ["DB_PORT"] = "5432"
os.environ["DB_NAME"] = str(DB_PATH)

# Override the PostgreSQL engine configuration with SQLite.
os.environ["TWIGGY_EVAL_DATABASE_URL"] = (
    f"sqlite:///{DB_PATH.as_posix()}"
)

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend import database
from backend.models import Restaurant, Dish
from backend.seed_data import import_restaurants, import_dishes


def setup():
    engine = create_engine(
        os.environ["TWIGGY_EVAL_DATABASE_URL"],
        connect_args={"check_same_thread": False},
    )

    Base.metadata.create_all(bind=engine)

    EvalSession = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = EvalSession()

    try:
        import_restaurants(db)
        import_dishes(db)
        db.commit()

        print("\nEvaluation database initialized.")

        print(
            "Restaurants:",
            db.query(Restaurant).count(),
        )

        print(
            "Dishes:",
            db.query(Dish).count(),
        )

        print("Database:", DB_PATH)

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
        engine.dispose()


if __name__ == "__main__":
    setup()
