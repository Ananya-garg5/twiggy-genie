
from sqlalchemy.orm import Session

from backend.models import Restaurant, Dish


def search_restaurants(
    db: Session,
    city: str,
    cuisine: str | None = None,
    min_rating: float | None = None
):
    query = db.query(Restaurant).filter(
        Restaurant.city.ilike(city),
        Restaurant.is_open == True
    )

    if cuisine:
        query = query.filter(
            Restaurant.cuisine.ilike(f"%{cuisine}%")
        )

    if min_rating is not None:
        query = query.filter(
            Restaurant.rating >= min_rating
        )

    return query.order_by(
        Restaurant.rating.desc()
    ).all()

def get_restaurant_menu(db: Session, restaurant_id: str):
    return db.query(Dish).filter(
        Dish.restaurant_id == restaurant_id
    ).all()