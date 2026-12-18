from typing import Dict
from fastapi import HTTPException, status

from app.models.order import OrderStatus

# Strict linear state machine for kitchen/service order progression:
# PLACED -> ACCEPTED -> PREPARING -> READY -> SERVED
ALLOWED_ORDER_TRANSITIONS: Dict[OrderStatus, OrderStatus] = {
    OrderStatus.PLACED: OrderStatus.ACCEPTED,
    OrderStatus.ACCEPTED: OrderStatus.PREPARING,
    OrderStatus.PREPARING: OrderStatus.READY,
    OrderStatus.READY: OrderStatus.SERVED,
}


def validate_order_transition(
    current_status: OrderStatus,
    target_status: OrderStatus,
) -> None:
    """
    Validates that transitioning an order from `current_status` to `target_status`
    is permitted by the order lifecycle state machine.
    Raises HTTP 400 Bad Request on any invalid or out-of-order transition.
    """
    expected_next = ALLOWED_ORDER_TRANSITIONS.get(current_status)
    if expected_next is None or expected_next != target_status:
        expected_hint = (
            f" Allowed next status from '{current_status.value}': '{expected_next.value}'."
            if expected_next is not None
            else f" No further transitions allowed from '{current_status.value}'."
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid status transition: cannot move order from "
                f"'{current_status.value}' to '{target_status.value}'.{expected_hint}"
            ),
        )
