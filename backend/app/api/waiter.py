import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db, require_roles
from app.models.order import Order, OrderStatus
from app.models.table import SessionStatus, Table, TableSession
from app.models.user import User, UserRole
from app.schemas.waiter import (
    BillRequestResponse,
    WaiterOrderItemRead,
    WaiterOrderRead,
    WaiterTableRead,
    WaiterTableStatusUpdate,
)
from app.services.order_transitions import validate_order_transition
from app.services.websocket_manager import ws_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/waiter", tags=["Waiter Portal"])

# Only waiter, manager, and owner roles may access waiter endpoints
WAITER_ROLES = [UserRole.waiter, UserRole.manager, UserRole.owner]
WAITER_VISIBLE_STATUSES = [OrderStatus.READY, OrderStatus.SERVED]


def _waiter_order_query(db: Session, restaurant_id: int):
    """Base tenant-scoped Order query with eager-loaded items, session, and table."""
    return (
        db.query(Order)
        .options(
            joinedload(Order.order_items),
            joinedload(Order.table_session).joinedload(TableSession.table),
        )
        .filter(Order.restaurant_id == restaurant_id)
    )


def _to_waiter_order_read(order: Order) -> WaiterOrderRead:
    """Converts an Order ORM instance into WaiterOrderRead."""
    table_number: Optional[str] = None
    customer_name: Optional[str] = None
    if order.table_session:
        customer_name = order.table_session.customer_name
        if order.table_session.table:
            table_number = order.table_session.table.table_number

    return WaiterOrderRead(
        id=order.id,
        restaurant_id=order.restaurant_id,
        table_session_id=order.table_session_id,
        table_number=table_number,
        customer_name=customer_name,
        order_number=order.order_number,
        status=order.status,
        special_notes=order.special_notes,
        subtotal=order.subtotal,
        tax_amount=order.tax_amount,
        discount_amount=order.discount_amount,
        total_amount=order.total_amount,
        created_at=order.created_at,
        updated_at=order.updated_at,
        items=[WaiterOrderItemRead.model_validate(item) for item in order.order_items],
    )


def _to_waiter_table_read(
    table: Table,
    active_session: Optional[TableSession],
) -> WaiterTableRead:
    """Converts a Table ORM instance and optional active session into WaiterTableRead."""
    return WaiterTableRead(
        id=table.id,
        restaurant_id=table.restaurant_id,
        table_number=table.table_number,
        capacity=table.capacity,
        status=table.status,
        is_active=table.is_active,
        has_active_session=active_session is not None,
        active_session_id=active_session.id if active_session else None,
        customer_name=active_session.customer_name if active_session else None,
        created_at=table.created_at,
        updated_at=table.updated_at,
    )


@router.get("/orders", response_model=List[WaiterOrderRead])
def list_waiter_orders(
    status_filter: Optional[OrderStatus] = Query(None, alias="status"),
    table_number: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WAITER_ROLES)),
) -> List[WaiterOrderRead]:
    """
    Lists waiter-relevant orders (READY and SERVED by default) for the authenticated
    user's restaurant, with optional status, table number, and search filters.
    """
    query = _waiter_order_query(db, current_user.restaurant_id)

    if status_filter is not None:
        if status_filter not in WAITER_VISIBLE_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Invalid waiter status filter '{status_filter.value}'. "
                    f"Allowed statuses: {', '.join(s.value for s in WAITER_VISIBLE_STATUSES)}."
                ),
            )
        query = query.filter(Order.status == status_filter)
    else:
        query = query.filter(Order.status.in_(WAITER_VISIBLE_STATUSES))

    orders = query.order_by(Order.created_at.asc(), Order.id.asc()).all()
    results = [_to_waiter_order_read(order) for order in orders]

    if table_number:
        tbl_target = table_number.strip().lower()
        results = [
            o for o in results
            if o.table_number and o.table_number.lower() == tbl_target
        ]

    if search:
        q = search.strip().lower()
        results = [
            o for o in results
            if q in o.order_number.lower()
            or (o.table_number and q in o.table_number.lower())
        ]

    return results


@router.get("/orders/{order_id}", response_model=WaiterOrderRead)
def get_waiter_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WAITER_ROLES)),
) -> WaiterOrderRead:
    """Retrieves a single order for the authenticated waiter's restaurant."""
    order = (
        _waiter_order_query(db, current_user.restaurant_id)
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )
    return _to_waiter_order_read(order)


@router.patch("/orders/{order_id}/served", response_model=WaiterOrderRead)
async def mark_order_served(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WAITER_ROLES)),
) -> WaiterOrderRead:
    """
    Marks a READY order as SERVED (READY -> SERVED) and broadcasts
    real-time updates to waiter, admin, and customer WebSocket clients.
    """
    order = (
        _waiter_order_query(db, current_user.restaurant_id)
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    validate_order_transition(order.status, OrderStatus.SERVED)

    order.status = OrderStatus.SERVED
    db.commit()
    db.refresh(order)

    logger.info(
        "Order %s (id=%s) marked SERVED by user %s (restaurant_id=%s)",
        order.order_number,
        order.id,
        current_user.id,
        current_user.restaurant_id,
    )

    order_read = _to_waiter_order_read(order)
    await ws_manager.emit_order_status_changed(
        restaurant_id=order.restaurant_id,
        table_session_id=order.table_session_id,
        new_status=order.status.value,
        order_data=order_read.model_dump(mode="json"),
    )
    return order_read


@router.get("/tables", response_model=List[WaiterTableRead])
def list_waiter_tables(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WAITER_ROLES)),
) -> List[WaiterTableRead]:
    """Lists all active tables for the restaurant along with any active dining session."""
    tables = (
        db.query(Table)
        .filter(
            Table.restaurant_id == current_user.restaurant_id,
            Table.is_active.is_(True),
        )
        .order_by(Table.table_number.asc())
        .all()
    )

    active_sessions = (
        db.query(TableSession)
        .filter(
            TableSession.restaurant_id == current_user.restaurant_id,
            TableSession.status == SessionStatus.active,
        )
        .all()
    )
    sessions_by_table: Dict[int, TableSession] = {
        sess.table_id: sess for sess in active_sessions
    }

    return [
        _to_waiter_table_read(table, sessions_by_table.get(table.id))
        for table in tables
    ]


@router.patch("/tables/{table_id}/status", response_model=WaiterTableRead)
def update_table_status(
    table_id: int,
    payload: WaiterTableStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WAITER_ROLES)),
) -> WaiterTableRead:
    """Updates the operational status of a dining table (available, occupied, reserved, inactive)."""
    table = (
        db.query(Table)
        .filter(
            Table.id == table_id,
            Table.restaurant_id == current_user.restaurant_id,
            Table.is_active.is_(True),
        )
        .first()
    )
    if not table:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Table not found",
        )

    table.status = payload.status
    db.commit()
    db.refresh(table)

    active_session = (
        db.query(TableSession)
        .filter(
            TableSession.restaurant_id == current_user.restaurant_id,
            TableSession.table_id == table.id,
            TableSession.status == SessionStatus.active,
        )
        .first()
    )

    logger.info(
        "Table %s (id=%s) status updated to '%s' by user %s (restaurant_id=%s)",
        table.table_number,
        table.id,
        table.status.value,
        current_user.id,
        current_user.restaurant_id,
    )
    return _to_waiter_table_read(table, active_session)


@router.post("/request-bill/{order_id}", response_model=BillRequestResponse)
async def request_bill(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WAITER_ROLES)),
) -> BillRequestResponse:
    """
    Requests the bill for a SERVED order and notifies admin/cashier and waiter
    WebSocket clients in real time.
    """
    order = (
        _waiter_order_query(db, current_user.restaurant_id)
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    if order.status != OrderStatus.SERVED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cannot request bill for order in '{order.status.value}' status. "
                f"Order must be 'SERVED'."
            ),
        )

    table_number = (
        order.table_session.table.table_number
        if order.table_session and order.table_session.table
        else None
    )
    requested_at = datetime.now(timezone.utc)

    response = BillRequestResponse(
        order_id=order.id,
        order_number=order.order_number,
        table_number=table_number,
        total_amount=order.total_amount,
        status=order.status,
        message=f"Bill requested for order #{order.order_number}",
        requested_at=requested_at,
    )

    await ws_manager.broadcast_to_groups(
        restaurant_id=order.restaurant_id,
        groups=("admin", "waiter"),
        event_type="bill_requested",
        data=response.model_dump(mode="json"),
    )

    logger.info(
        "Bill requested for order %s (id=%s) by user %s (restaurant_id=%s)",
        order.order_number,
        order.id,
        current_user.id,
        current_user.restaurant_id,
    )
    return response
