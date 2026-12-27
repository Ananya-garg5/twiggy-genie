
from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.models import Order


CANCELLABLE_STATUSES = [
    "PLACED",
    "ACCEPTED",
    "PREPARING"
]


def cancel_order(db: Session, order_id: int, user_id: int):

    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == user_id
    ).first()

    if order is None:
        raise HTTPException(404, "Order not found.")

    if order.status not in CANCELLABLE_STATUSES:
        raise HTTPException(
            400,
            f"Order cannot be cancelled because its status is {order.status}."
        )

    order.status = "CANCELLED"

    db.commit()
    db.refresh(order)

    return {
        "message": "Order cancelled successfully.",
        "order_id": order.id,
        "status": order.status
    }
