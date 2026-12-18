"""
Phase 4 customer ordering endpoints: QR -> table session -> menu -> order -> track.

All routes are rate-limited per client IP. Everything except POST /public/sessions
requires the customer table-session JWT returned by POST /public/sessions.
"""
import secrets
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db, get_public_user
from app.api.kitchen import _kitchen_order_query, _to_kitchen_order_read
from app.core.config import settings
from app.core.qr import decode_table_qr_token
from app.core.security import create_session_token
from app.models.menu import Category, MenuItem, Modifier
from app.models.order import Order, OrderItem, OrderStatus
from app.models.restaurant import Restaurant
from app.models.table import SessionStatus, Table, TableSession
from app.schemas.public import (
    CategoryResponse,
    MenuItemResponse,
    MenuResponse,
    ModifierGroupResponse,
    ModifierOptionResponse,
    OrderCreate,
    OrderDetailItem,
    OrderDetailResponse,
    OrderResponse,
    SessionCreate,
    SessionResponse,
)
from app.services.websocket_manager import ws_manager
from app.utils.rate_limiter import rate_limit

router = APIRouter(prefix="/public", tags=["Public Customer Ordering"], dependencies=[Depends(rate_limit)])

CENT = Decimal("0.01")
PERCENT = Decimal("100")


def _as_utc(value: datetime) -> datetime:
    """Timestamps are stored as UTC; SQLite hands them back naive."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _utc_now_naive() -> datetime:
    """Naive UTC 'now' for comparing against stored expires_at values."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _order_summary(order: Order) -> OrderResponse:
    return OrderResponse(
        order_id=order.id,
        order_number=order.order_number,
        status=order.status.value,
        total=str(order.total_amount),
        created_at=order.created_at,
    )


def _session_order(db: Session, current: dict, order_id: int) -> Order:
    """Fetches an order that belongs to the caller's table session (404 otherwise)."""
    order = (
        db.query(Order)
        .filter(
            Order.id == order_id,
            Order.table_session_id == current["session_id"],
            Order.restaurant_id == current["restaurant_id"],
        )
        .first()
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order


def _menu_item_response(item: MenuItem) -> MenuItemResponse:
    """Groups active modifiers by group_name; prices are strings to keep Decimal precision."""
    groups: Dict[str, List[ModifierOptionResponse]] = {}
    for mod in item.modifiers:
        if mod.is_active and mod.is_available:
            groups.setdefault(mod.group_name, []).append(
                ModifierOptionResponse(id=mod.id, name=mod.name, price=str(mod.price_delta))
            )
    return MenuItemResponse(
        id=item.id,
        name=item.name,
        description=item.description,
        price=str(item.price),
        gst_rate=str(item.gst_rate),
        veg=item.is_veg,
        category_id=item.category_id,
        image_url=item.image_url,
        modifiers=[ModifierGroupResponse(name=name, options=opts) for name, opts in groups.items()],
    )


@router.post("/sessions", response_model=SessionResponse)
def create_session(payload: SessionCreate, db: Session = Depends(get_db)):
    """Exchanges a table QR token for a customer session token (reuses an active session)."""
    try:
        qr = decode_table_qr_token(payload.qr_token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="QR code token has expired")
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or tampered QR code token")

    restaurant_id = qr.get("restaurant_id")
    table_id = qr.get("table_id")
    qr_version = qr.get("qr_version")
    if not restaurant_id or not table_id or not qr_version:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing required claims in QR token")

    table = (
        db.query(Table)
        .join(Restaurant, Restaurant.id == Table.restaurant_id)
        .filter(
            Table.id == table_id,
            Table.restaurant_id == restaurant_id,
            Table.is_active.is_(True),
            Restaurant.is_active.is_(True),
        )
        .first()
    )
    if table is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Table not found or inactive")
    if table.qr_code_token != qr_version:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This QR code is no longer valid. Please ask restaurant staff for an updated QR code.",
        )

    session = (
        db.query(TableSession)
        .filter(
            TableSession.table_id == table.id,
            TableSession.status == SessionStatus.active,
            TableSession.expires_at > _utc_now_naive(),
        )
        .order_by(TableSession.id.desc())
        .first()
    )
    if session is None:
        session = TableSession(
            restaurant_id=table.restaurant_id,
            table_id=table.id,
            session_token=secrets.token_hex(32),
            status=SessionStatus.active,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.SESSION_TIMEOUT_HOURS),
        )
        db.add(session)
        db.commit()

    expires_at = _as_utc(session.expires_at)
    token = create_session_token(session.id, table.restaurant_id, table.id, expires_at)
    return SessionResponse(
        session_token=token,
        restaurant_name=table.restaurant.name,
        table_number=table.table_number,
        expires_at=expires_at,
    )


@router.get("/menu", response_model=MenuResponse)
def get_menu(current: dict = Depends(get_public_user), db: Session = Depends(get_db)):
    """Active categories and available items (with active modifiers) for the session's restaurant."""
    restaurant_id = current["restaurant_id"]
    categories = (
        db.query(Category)
        .filter(Category.restaurant_id == restaurant_id, Category.is_active.is_(True))
        .order_by(Category.display_order, Category.id)
        .all()
    )
    category_ids = {c.id for c in categories}
    items = (
        db.query(MenuItem)
        .options(joinedload(MenuItem.modifiers))
        .filter(
            MenuItem.restaurant_id == restaurant_id,
            MenuItem.is_active.is_(True),
            MenuItem.is_available.is_(True),
        )
        .order_by(MenuItem.id)
        .all()
    )
    return MenuResponse(
        categories=[CategoryResponse(id=c.id, name=c.name, display_order=c.display_order) for c in categories],
        items=[_menu_item_response(i) for i in items if i.category_id in category_ids],
    )


@router.post("/orders", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order(
    payload: OrderCreate,
    current: dict = Depends(get_public_user),
    db: Session = Depends(get_db),
):
    """
    Places an order for the caller's table session. Prices, GST and modifier deltas are
    always read from the database; client-sent amounts are ignored.
    """
    restaurant_id = current["restaurant_id"]
    subtotal = Decimal("0.00")
    tax_total = Decimal("0.00")
    order_items: List[OrderItem] = []

    for line in payload.items:
        item = (
            db.query(MenuItem)
            .filter(
                MenuItem.id == line.menu_item_id,
                MenuItem.restaurant_id == restaurant_id,
                MenuItem.is_active.is_(True),
                MenuItem.is_available.is_(True),
            )
            .first()
        )
        if item is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Menu item is unavailable")

        modifier_ids = [m.modifier_id for m in line.modifiers]
        if len(set(modifier_ids)) != len(modifier_ids):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Duplicate modifier selected")

        modifiers: List[Modifier] = []
        if modifier_ids:
            modifiers = (
                db.query(Modifier)
                .filter(
                    Modifier.id.in_(modifier_ids),
                    Modifier.menu_item_id == item.id,
                    Modifier.restaurant_id == restaurant_id,
                    Modifier.is_active.is_(True),
                    Modifier.is_available.is_(True),
                )
                .all()
            )
            if len(modifiers) != len(modifier_ids):
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid modifier for item")

        unit_price = item.price + sum((m.price_delta for m in modifiers), Decimal("0.00"))
        unit_gst = (unit_price * item.gst_rate / PERCENT).quantize(CENT, rounding=ROUND_HALF_UP)
        line_base = unit_price * line.quantity
        line_gst = unit_gst * line.quantity
        subtotal += line_base
        tax_total += line_gst

        order_items.append(
            OrderItem(
                restaurant_id=restaurant_id,
                menu_item_id=item.id,
                item_name=item.name,
                unit_price=unit_price,
                quantity=line.quantity,
                subtotal=line_base + line_gst,
                selected_modifiers=[
                    {"modifier_id": m.id, "name": m.name, "price_delta": str(m.price_delta)} for m in modifiers
                ],
            )
        )

    order = Order(
        restaurant_id=restaurant_id,
        table_session_id=current["session_id"],
        order_number=f"KD-{secrets.token_hex(4).upper()}",
        status=OrderStatus.PLACED,
        subtotal=subtotal,
        tax_amount=tax_total,
        discount_amount=Decimal("0.00"),
        total_amount=subtotal + tax_total,
        special_notes=payload.special_notes,
        order_items=order_items,
    )
    db.add(order)
    db.commit()

    # Notify kitchen and admin dashboards (same payload shape as the kitchen API).
    order = _kitchen_order_query(db, restaurant_id).filter(Order.id == order.id).first()
    await ws_manager.emit_order_created(
        restaurant_id=restaurant_id,
        order_data=_to_kitchen_order_read(order).model_dump(mode="json"),
    )
    return _order_summary(order)


@router.get("/orders", response_model=List[OrderResponse])
def list_orders(current: dict = Depends(get_public_user), db: Session = Depends(get_db)):
    """Orders placed during the caller's table session, newest first."""
    orders = (
        db.query(Order)
        .filter(
            Order.table_session_id == current["session_id"],
            Order.restaurant_id == current["restaurant_id"],
        )
        .order_by(Order.id.desc())
        .all()
    )
    return [_order_summary(o) for o in orders]


@router.get("/orders/{order_id}", response_model=OrderDetailResponse)
def get_order(order_id: int, current: dict = Depends(get_public_user), db: Session = Depends(get_db)):
    order = _session_order(db, current, order_id)
    items = [
        OrderDetailItem(
            menu_item_id=oi.menu_item_id,
            item_name=oi.item_name,
            quantity=oi.quantity,
            unit_price=str(oi.unit_price),
            subtotal=str(oi.subtotal),
            selected_modifiers=oi.selected_modifiers or [],
        )
        for oi in order.order_items
    ]
    return OrderDetailResponse(**_order_summary(order).model_dump(), items=items)


@router.delete("/orders/{order_id}", response_model=OrderResponse)
async def cancel_order(order_id: int, current: dict = Depends(get_public_user), db: Session = Depends(get_db)):
    """Customers may cancel only while the order is still PLACED (kitchen has not accepted it)."""
    order = _session_order(db, current, order_id)
    if order.status != OrderStatus.PLACED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only placed orders can be cancelled")
    order.status = OrderStatus.CANCELLED
    db.commit()
    order = _kitchen_order_query(db, current["restaurant_id"]).filter(Order.id == order.id).first()
    await ws_manager.emit_order_status_changed(
        restaurant_id=order.restaurant_id,
        table_session_id=order.table_session_id,
        new_status=order.status.value,
        order_data=_to_kitchen_order_read(order).model_dump(mode="json"),
    )
    return _order_summary(order)
