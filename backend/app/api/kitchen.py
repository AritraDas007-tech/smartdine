from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db, require_roles
from app.models.order import Order, OrderStatus
from app.models.table import TableSession
from app.models.user import User, UserRole
from app.schemas.kitchen import KitchenOrderItemRead, KitchenOrderRead
from app.services.order_transitions import validate_order_transition
from app.services.websocket_manager import ws_manager

router = APIRouter(prefix="/kitchen", tags=["Kitchen Display"])

# Only chef and manager roles may access kitchen endpoints and update order statuses
KITCHEN_ROLES = [UserRole.chef, UserRole.manager]

ACTIVE_KITCHEN_STATUSES = [
    OrderStatus.PLACED,
    OrderStatus.ACCEPTED,
    OrderStatus.PREPARING,
    OrderStatus.READY,
]


def _to_kitchen_order_read(order: Order) -> KitchenOrderRead:
    """Converts an Order ORM instance with loaded relations into KitchenOrderRead."""
    table_number: Optional[str] = None
    if order.table_session and order.table_session.table:
        table_number = order.table_session.table.table_number

    return KitchenOrderRead(
        id=order.id,
        restaurant_id=order.restaurant_id,
        table_session_id=order.table_session_id,
        table_number=table_number,
        order_number=order.order_number,
        status=order.status,
        special_notes=order.special_notes,
        total_amount=order.total_amount,
        created_at=order.created_at,
        updated_at=order.updated_at,
        items=[KitchenOrderItemRead.model_validate(item) for item in order.order_items],
    )


def _kitchen_order_query(db: Session, restaurant_id: int):
    """Base tenant-scoped Order query with eager-loaded items and table metadata."""
    return (
        db.query(Order)
        .options(
            joinedload(Order.order_items),
            joinedload(Order.table_session).joinedload(TableSession.table),
        )
        .filter(Order.restaurant_id == restaurant_id)
    )


async def _transition_order_status(
    order_id: int,
    target_status: OrderStatus,
    db: Session,
    current_user: User,
) -> KitchenOrderRead:
    """
    Validates tenant ownership and strict state-machine transition for an order,
    persists the new status, and broadcasts real-time WebSocket notifications.
    """
    order = (
        _kitchen_order_query(db, current_user.restaurant_id)
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    validate_order_transition(order.status, target_status)

    order.status = target_status
    db.commit()
    db.refresh(order)

    order_read = _to_kitchen_order_read(order)
    await ws_manager.emit_order_status_changed(
        restaurant_id=order.restaurant_id,
        table_session_id=order.table_session_id,
        new_status=order.status.value,
        order_data=order_read.model_dump(mode="json"),
    )
    return order_read


@router.get("/orders", response_model=List[KitchenOrderRead])
def list_active_kitchen_orders(
    status_filter: Optional[OrderStatus] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*KITCHEN_ROLES)),
) -> List[KitchenOrderRead]:
    """
    Lists active kitchen orders (PLACED, ACCEPTED, PREPARING, READY)
    for the authenticated staff member's restaurant, ordered oldest-first (FIFO).
    """
    query = _kitchen_order_query(db, current_user.restaurant_id)

    if status_filter is not None:
        if status_filter not in ACTIVE_KITCHEN_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Invalid kitchen status filter '{status_filter.value}'. "
                    f"Allowed active statuses: {', '.join(s.value for s in ACTIVE_KITCHEN_STATUSES)}."
                ),
            )
        query = query.filter(Order.status == status_filter)
    else:
        query = query.filter(Order.status.in_(ACTIVE_KITCHEN_STATUSES))

    orders = query.order_by(Order.created_at.asc(), Order.id.asc()).all()
    return [_to_kitchen_order_read(order) for order in orders]


@router.post("/orders/{order_id}/accept", response_model=KitchenOrderRead)
async def accept_kitchen_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*KITCHEN_ROLES)),
) -> KitchenOrderRead:
    """Accepts a newly placed order (PLACED -> ACCEPTED)."""
    return await _transition_order_status(
        order_id=order_id,
        target_status=OrderStatus.ACCEPTED,
        db=db,
        current_user=current_user,
    )


@router.post("/orders/{order_id}/preparing", response_model=KitchenOrderRead)
async def mark_order_preparing(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*KITCHEN_ROLES)),
) -> KitchenOrderRead:
    """Marks an accepted order as being prepared (ACCEPTED -> PREPARING)."""
    return await _transition_order_status(
        order_id=order_id,
        target_status=OrderStatus.PREPARING,
        db=db,
        current_user=current_user,
    )


@router.post("/orders/{order_id}/ready", response_model=KitchenOrderRead)
async def mark_order_ready(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*KITCHEN_ROLES)),
) -> KitchenOrderRead:
    """Marks a preparing order as ready to serve (PREPARING -> READY)."""
    return await _transition_order_status(
        order_id=order_id,
        target_status=OrderStatus.READY,
        db=db,
        current_user=current_user,
    )


@router.post("/orders/{order_id}/serve", response_model=KitchenOrderRead)
async def mark_order_served(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*KITCHEN_ROLES)),
) -> KitchenOrderRead:
    """Marks a ready order as served (READY -> SERVED)."""
    return await _transition_order_status(
        order_id=order_id,
        target_status=OrderStatus.SERVED,
        db=db,
        current_user=current_user,
    )
