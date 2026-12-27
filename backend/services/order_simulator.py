from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.models import Order


ORDER_STATUSES = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED"
]


def advance_order_status(db: Session, order_id: int, user_id: int):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == user_id
    ).first()

    if order is None:
        raise HTTPException(404, "Order not found.")
    if order.status == "CANCELLED":
        raise HTTPException(
            400,
            "Cancelled orders cannot be advanced."
    )

    current_index = ORDER_STATUSES.index(order.status)

    if current_index == len(ORDER_STATUSES) - 1:
        return {
            "message": "Order is already delivered.",
            "order_id": order.id,
            "status": order.status
        }

    order.status = ORDER_STATUSES[current_index + 1]

    db.commit()
    db.refresh(order)

    return {
        "message": "Order status updated.",
        "order_id": order.id,
        "status": order.status
    }