import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.models.menu import Category, MenuItem
from app.models.order import Order, OrderItem, OrderStatus
from app.models.restaurant import Restaurant
from app.models.table import SessionStatus, Table, TableSession
from app.services.order_transitions import ALLOWED_ORDER_TRANSITIONS, validate_order_transition

client = TestClient(app)

ALL_STATUSES = list(OrderStatus)
VALID_PAIRS = set(ALLOWED_ORDER_TRANSITIONS.items())


@pytest.mark.parametrize("current_status", ALL_STATUSES)
@pytest.mark.parametrize("target_status", ALL_STATUSES)
def test_validate_order_transition_matrix(current_status: OrderStatus, target_status: OrderStatus):
    """
    Exhaustively tests all 49 (current_status, target_status) combinations.
    Only PLACED->ACCEPTED, ACCEPTED->PREPARING, PREPARING->READY, and READY->SERVED are allowed.
    """
    if (current_status, target_status) in VALID_PAIRS:
        validate_order_transition(current_status, target_status)
    else:
        with pytest.raises(HTTPException) as exc_info:
            validate_order_transition(current_status, target_status)
        assert exc_info.value.status_code == 400
        assert "Invalid status transition" in exc_info.value.detail


@pytest.fixture(scope="module")
def transition_api_context():
    """Creates a temporary order and cleans up after transition API tests."""
    db = SessionLocal()
    created_order_ids = []
    created_session_ids = []
    try:
        rest = db.query(Restaurant).filter(Restaurant.slug == "spice-garden").first()
        assert rest is not None
        table = db.query(Table).filter(Table.restaurant_id == rest.id).first()
        assert table is not None
        menu_item = db.query(MenuItem).filter(MenuItem.restaurant_id == rest.id).first()
        if not menu_item:
            cat = Category(restaurant_id=rest.id, name="Trans Cat", display_order=1)
            db.add(cat)
            db.flush()
            menu_item = MenuItem(
                restaurant_id=rest.id,
                category_id=cat.id,
                name="Trans Dish",
                price=Decimal("150.00"),
                is_veg=True,
                is_available=True,
                is_active=True,
            )
            db.add(menu_item)
            db.flush()

        session = TableSession(
            restaurant_id=rest.id,
            table_id=table.id,
            session_token=f"trans_{uuid.uuid4().hex}",
            status=SessionStatus.active,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=3),
        )
        db.add(session)
        db.flush()
        created_session_ids.append(session.id)

        order = Order(
            restaurant_id=rest.id,
            table_session_id=session.id,
            order_number=f"TR-{uuid.uuid4().hex[:8].upper()}",
            status=OrderStatus.PLACED,
            subtotal=Decimal("150.00"),
            tax_amount=Decimal("7.50"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("157.50"),
        )
        db.add(order)
        db.flush()
        db.add(
            OrderItem(
                restaurant_id=rest.id,
                order_id=order.id,
                menu_item_id=menu_item.id,
                item_name=menu_item.name,
                unit_price=Decimal("150.00"),
                quantity=1,
                subtotal=Decimal("150.00"),
            )
        )
        created_order_ids.append(order.id)
        db.commit()

        login_resp = client.post(
            "/auth/login",
            json={"email": "chef@spicegarden.com", "password": "Password123!"},
        )
        assert login_resp.status_code == 200
        chef_token = login_resp.json()["access_token"]

        yield {
            "chef_headers": {"Authorization": f"Bearer {chef_token}"},
            "order_id": order.id,
        }
    finally:
        if created_order_ids:
            db.query(OrderItem).filter(OrderItem.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(Order).filter(Order.id.in_(created_order_ids)).delete(synchronize_session=False)
        if created_session_ids:
            db.query(TableSession).filter(TableSession.id.in_(created_session_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_full_lifecycle_transitions_and_invalid_rejections(transition_api_context):
    """
    Tests every step of PLACED -> ACCEPTED -> PREPARING -> READY -> SERVED via API,
    rejecting invalid/skipped/backward transitions at each stage with 400.
    """
    headers = transition_api_context["chef_headers"]
    order_id = transition_api_context["order_id"]

    # From PLACED: preparing, ready, serve are invalid (400)
    assert client.post(f"/kitchen/orders/{order_id}/preparing", headers=headers).status_code == 400
    assert client.post(f"/kitchen/orders/{order_id}/ready", headers=headers).status_code == 400
    assert client.post(f"/kitchen/orders/{order_id}/serve", headers=headers).status_code == 400

    # 1. PLACED -> ACCEPTED
    r1 = client.post(f"/kitchen/orders/{order_id}/accept", headers=headers)
    assert r1.status_code == 200
    assert r1.json()["status"] == "ACCEPTED"

    # From ACCEPTED: accept, ready, serve are invalid (400)
    assert client.post(f"/kitchen/orders/{order_id}/accept", headers=headers).status_code == 400
    assert client.post(f"/kitchen/orders/{order_id}/ready", headers=headers).status_code == 400
    assert client.post(f"/kitchen/orders/{order_id}/serve", headers=headers).status_code == 400

    # 2. ACCEPTED -> PREPARING
    r2 = client.post(f"/kitchen/orders/{order_id}/preparing", headers=headers)
    assert r2.status_code == 200
    assert r2.json()["status"] == "PREPARING"

    # From PREPARING: accept, preparing, serve are invalid (400)
    assert client.post(f"/kitchen/orders/{order_id}/accept", headers=headers).status_code == 400
    assert client.post(f"/kitchen/orders/{order_id}/preparing", headers=headers).status_code == 400
    assert client.post(f"/kitchen/orders/{order_id}/serve", headers=headers).status_code == 400

    # 3. PREPARING -> READY
    r3 = client.post(f"/kitchen/orders/{order_id}/ready", headers=headers)
    assert r3.status_code == 200
    assert r3.json()["status"] == "READY"

    # From READY: accept, preparing, ready are invalid (400)
    assert client.post(f"/kitchen/orders/{order_id}/accept", headers=headers).status_code == 400
    assert client.post(f"/kitchen/orders/{order_id}/preparing", headers=headers).status_code == 400
    assert client.post(f"/kitchen/orders/{order_id}/ready", headers=headers).status_code == 400

    # 4. READY -> SERVED
    r4 = client.post(f"/kitchen/orders/{order_id}/serve", headers=headers)
    assert r4.status_code == 200
    assert r4.json()["status"] == "SERVED"

    # From SERVED: all transitions are invalid (400)
    for action in ("accept", "preparing", "ready", "serve"):
        assert client.post(f"/kitchen/orders/{order_id}/{action}", headers=headers).status_code == 400

    # Nonexistent order returns 404
    assert client.post("/kitchen/orders/99999999/accept", headers=headers).status_code == 404
