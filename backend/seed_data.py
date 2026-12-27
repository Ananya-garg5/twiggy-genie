
import csv
from pathlib import Path

from sqlalchemy import select

from backend.database import Base, engine, SessionLocal
from backend import models
from backend.models import Restaurant, Dish


DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def parse_bool(value):
    return value.strip().lower() == "true"


def import_restaurants(db):
    file_path = DATA_DIR / "restaurants.csv"

    with file_path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)

        restaurants = []

        for row in reader:
            restaurant = Restaurant(
                id=row["id"],
                name=row["name"],
                city=row["city"],
                cuisine=row["cuisine"],
                description=row["description"],
                latitude=float(row["lat"]),
                longitude=float(row["lng"]),
                rating=float(row["rating"]),
                open_hours=row["open_hours"],
                is_open=parse_bool(row["is_open"]),
                price_band=int(row["price_band"]),
            )

            restaurants.append(restaurant)

    db.add_all(restaurants)
    db.flush()

    print(f"Imported {len(restaurants)} restaurants.")


def import_dishes(db):
    file_path = DATA_DIR / "dishes.csv"

    with file_path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)

        dishes = []

        for row in reader:
            dish = Dish(
                id=row["id"],
                restaurant_id=row["restaurant_id"],
                name=row["name"],
                veg_type=row["veg_type"].strip().lower(),
                jain_friendly=parse_bool(row["jain_friendly"]),
                spice_level=int(row["spice_level"]),
                allergens=row["allergens"].strip() or None,
                price=float(row["price"]),
                prep_minutes=int(row["prep_minutes"]),
                rating=float(row["rating"]),
            )

            dishes.append(dish)

    db.add_all(dishes)
    db.flush()

    print(f"Imported {len(dishes)} dishes.")


def seed_database():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    try:
        # Prevent accidental duplicate imports.
        existing_restaurant = db.scalar(
            select(Restaurant.id).limit(1)
        )

        existing_dish = db.scalar(
            select(Dish.id).limit(1)
        )

        if existing_restaurant or existing_dish:
            print("Data already exists. Import cancelled.")
            return

        import_restaurants(db)
        import_dishes(db)

        db.commit()
        print("Dataset imported successfully!")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
