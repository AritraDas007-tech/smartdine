import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import jwt
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.models.menu import Category, MenuItem
from app.models.order import Order, OrderItem, OrderStatus
from app.models.restaurant import Restaurant
from app.models.table import SessionStatus, Table, TableSession, TableStatus
from app.models.user import User, UserRole

client = TestClient(app)


@pytest.fixture(scope="module")
def waiter_test_context():
    """Creates sample orders/sessions for Waiter Module tests and cleans up afterward."""
    db = SessionLocal()
    created_order_ids = []
    created_session_ids = []
    try:
        rest1 = db.query(Restaurant).filter(Restaurant.slug == "spice-garden").first()
        assert rest1 is not None

        rest2 = db.query(Restaurant).filter(Restaurant.slug == "rest-two").first()
        if not rest2:
            rest2 = Restaurant(
                name="Second Restaurant",
                slug="rest-two",
                currency="INR",
                is_active=True,
            )
            db.add(rest2)
            db.flush()

        user_rest2 = db.query(User).filter(User.email == "manager@resttwo.com").first()
        if not user_rest2:
            user_rest2 = User(
                restaurant_id=rest2.id,
                email="manager@resttwo.com",
                hashed_password=get_password_hash("Password123!"),
                full_name="Manager Two",
                role=UserRole.manager,
                is_active=True,
            )
            db.add(user_rest2)
            db.flush()

        table = db.query(Table).filter(Table.restaurant_id == rest1.id, Table.is_active.is_(True)).first()
        assert table is not None
        original_table_status = table.status

        menu_item = db.query(MenuItem).filter(MenuItem.restaurant_id == rest1.id).first()
        if not menu_item:
            cat = Category(restaurant_id=rest1.id, name="Waiter Cat", display_order=1)
            db.add(cat)
            db.flush()
            menu_item = MenuItem(
                restaurant_id=rest1.id,
                category_id=cat.id,
                name="Waiter Dish",
                price=Decimal("180.00"),
                is_veg=True,
                is_available=True,
                is_active=True,
            )
            db.add(menu_item)
            db.flush()

        session = TableSession(
            restaurant_id=rest1.id,
            table_id=table.id,
            session_token=f"w_sess_{uuid.uuid4().hex}",
            customer_name="Arjun Mehta",
            status=SessionStatus.active,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=3),
        )
        db.add(session)
        db.flush()
        created_session_ids.append(session.id)

        def _make_order(status_val: OrderStatus) -> Order:
            order = Order(
                restaurant_id=rest1.id,
                table_session_id=session.id,
                order_number=f"WT-{uuid.uuid4().hex[:8].upper()}",
                status=status_val,
                subtotal=Decimal("180.00"),
                tax_amount=Decimal("9.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("189.00"),
            )
            db.add(order)
            db.flush()
            db.add(
                OrderItem(
                    restaurant_id=rest1.id,
                    order_id=order.id,
                    menu_item_id=menu_item.id,
                    item_name=menu_item.name,
                    unit_price=Decimal("180.00"),
                    quantity=1,
                    subtotal=Decimal("180.00"),
                )
            )
            created_order_ids.append(order.id)
            return order

        ready_order = _make_order(OrderStatus.READY)
        placed_order = _make_order(OrderStatus.PLACED)
        db.commit()

        def _login(email: str) -> str:
            resp = client.post("/auth/login", json={"email": email, "password": "Password123!"})
            assert resp.status_code == 200
            return resp.json()["access_token"]

        customer_token = jwt.encode(
            {
                "sub": str(session.id),
                "type": "session",
                "restaurant_id": rest1.id,
                "table_id": table.id,
                "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
            },
            settings.JWT_SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )

        yield {
            "waiter": _login("waiter@spicegarden.com"),
            "manager": _login("manager@spicegarden.com"),
            "owner": _login("owner@spicegarden.com"),
            "chef": _login("chef@spicegarden.com"),
            "cashier": _login("cashier@spicegarden.com"),
            "rest2_manager": _login("manager@resttwo.com"),
            "customer": customer_token,
            "ready_order_id": ready_order.id,
            "ready_order_number": ready_order.order_number,
            "placed_order_id": placed_order.id,
            "table_id": table.id,
            "table_number": table.table_number,
        }
    finally:
        # Restore table status
        tbl = db.query(Table).filter(Table.id == table.id).first()
        if tbl:
            tbl.status = original_table_status
        if created_order_ids:
            db.query(OrderItem).filter(OrderItem.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(Order).filter(Order.id.in_(created_order_ids)).delete(synchronize_session=False)
        if created_session_ids:
            db.query(TableSession).filter(TableSession.id.in_(created_session_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_waiter_rbac_enforcement(waiter_test_context):
    """Only waiter, manager, and owner may access waiter endpoints."""
    ready_id = waiter_test_context["ready_order_id"]
    table_id = waiter_test_context["table_id"]

    for allowed_role in ("waiter", "manager", "owner"):
        headers = {"Authorization": f"Bearer {waiter_test_context[allowed_role]}"}
        assert client.get("/waiter/orders", headers=headers).status_code == 200
        assert client.get(f"/waiter/orders/{ready_id}", headers=headers).status_code == 200
        assert client.get("/waiter/tables", headers=headers).status_code == 200

    for denied_role in ("chef", "cashier"):
        headers = {"Authorization": f"Bearer {waiter_test_context[denied_role]}"}
        assert client.get("/waiter/orders", headers=headers).status_code == 403
        assert client.patch(f"/waiter/orders/{ready_id}/served", headers=headers).status_code == 403
        assert client.patch(
            f"/waiter/tables/{table_id}/status",
            headers=headers,
            json={"status": "occupied"},
        ).status_code == 403
        assert client.post(f"/waiter/request-bill/{ready_id}", headers=headers).status_code == 403

    cust_headers = {"Authorization": f"Bearer {waiter_test_context['customer']}"}
    assert client.get("/waiter/orders", headers=cust_headers).status_code == 401
    assert client.get("/waiter/orders").status_code == 401


def test_waiter_tenant_isolation(waiter_test_context):
    """Restaurant 2 manager cannot access or mutate restaurant 1 orders or tables."""
    r2_headers = {"Authorization": f"Bearer {waiter_test_context['rest2_manager']}"}
    ready_id = waiter_test_context["ready_order_id"]
    table_id = waiter_test_context["table_id"]

    orders_resp = client.get("/waiter/orders", headers=r2_headers)
    assert orders_resp.status_code == 200
    assert all(o["id"] != ready_id for o in orders_resp.json())

    tables_resp = client.get("/waiter/tables", headers=r2_headers)
    assert tables_resp.status_code == 200
    assert all(t["id"] != table_id for t in tables_resp.json())

    assert client.get(f"/waiter/orders/{ready_id}", headers=r2_headers).status_code == 404
    assert client.patch(f"/waiter/orders/{ready_id}/served", headers=r2_headers).status_code == 404
    assert client.patch(
        f"/waiter/tables/{table_id}/status",
        headers=r2_headers,
        json={"status": "occupied"},
    ).status_code == 404
    assert client.post(f"/waiter/request-bill/{ready_id}", headers=r2_headers).status_code == 404


def test_waiter_list_search_filter_and_table_status(waiter_test_context):
    """Tests order filtering/search and table status updates."""
    headers = {"Authorization": f"Bearer {waiter_test_context['waiter']}"}
    order_num = waiter_test_context["ready_order_number"]
    table_num = waiter_test_context["table_number"]
    table_id = waiter_test_context["table_id"]

    # Search by order number
    resp = client.get(f"/waiter/orders?status=READY&search={order_num}", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["order_number"] == order_num
    assert data[0]["customer_name"] == "Arjun Mehta"
    assert data[0]["table_number"] == table_num

    # Invalid status filter rejected
    assert client.get("/waiter/orders?status=PLACED", headers=headers).status_code == 400

    # Update table status
    tbl_resp = client.patch(
        f"/waiter/tables/{table_id}/status",
        headers=headers,
        json={"status": "occupied"},
    )
    assert tbl_resp.status_code == 200
    assert tbl_resp.json()["status"] == "occupied"
    assert tbl_resp.json()["has_active_session"] is True


def test_waiter_invalid_transitions_and_bill_rules(waiter_test_context):
    """Cannot serve PLACED order or request bill before SERVED."""
    headers = {"Authorization": f"Bearer {waiter_test_context['waiter']}"}
    placed_id = waiter_test_context["placed_order_id"]
    ready_id = waiter_test_context["ready_order_id"]

    # PLACED -> SERVED is invalid (400)
    assert client.patch(f"/waiter/orders/{placed_id}/served", headers=headers).status_code == 400

    # Requesting bill for PLACED or READY order is invalid (400)
    assert client.post(f"/waiter/request-bill/{placed_id}", headers=headers).status_code == 400
    assert client.post(f"/waiter/request-bill/{ready_id}", headers=headers).status_code == 400


def test_waiter_serve_order_and_bill_request_with_websocket_broadcasts(waiter_test_context):
    """
    Serving a READY order transitions it to SERVED and broadcasts `order_served`
    to waiter & admin, plus `order_status_changed` to customer.
    Requesting a bill broadcasts `bill_requested` to admin & waiter.
    """
    waiter_headers = {"Authorization": f"Bearer {waiter_test_context['waiter']}"}
    ready_id = waiter_test_context["ready_order_id"]

    with (
        client.websocket_connect(f"/ws/waiter?token={waiter_test_context['waiter']}") as ws_waiter,
        client.websocket_connect(f"/ws/admin?token={waiter_test_context['owner']}") as ws_admin,
        client.websocket_connect(f"/ws/customer?token={waiter_test_context['customer']}") as ws_cust,
    ):
        # 1. Serve READY order
        serve_resp = client.patch(f"/waiter/orders/{ready_id}/served", headers=waiter_headers)
        assert serve_resp.status_code == 200
        assert serve_resp.json()["status"] == "SERVED"

        # Verify WebSocket broadcasts
        w_msg = ws_waiter.receive_json()
        assert w_msg["event"] == "order_served"
        assert w_msg["data"]["id"] == ready_id

        a_msg = ws_admin.receive_json()
        assert a_msg["event"] == "order_served"
        assert a_msg["data"]["status"] == "SERVED"

        c_msg = ws_cust.receive_json()
        assert c_msg["event"] == "order_status_changed"
        assert c_msg["data"]["status"] == "SERVED"

        # Serving again (SERVED -> SERVED) is rejected with 400
        assert client.patch(f"/waiter/orders/{ready_id}/served", headers=waiter_headers).status_code == 400

        # 2. Request bill for SERVED order
        bill_resp = client.post(f"/waiter/request-bill/{ready_id}", headers=waiter_headers)
        assert bill_resp.status_code == 200
        bill_data = bill_resp.json()
        assert bill_data["order_id"] == ready_id
        assert bill_data["status"] == "SERVED"

        admin_bill_msg = ws_admin.receive_json()
        assert admin_bill_msg["event"] == "bill_requested"
        assert admin_bill_msg["data"]["order_id"] == ready_id

        waiter_bill_msg = ws_waiter.receive_json()
        assert waiter_bill_msg["event"] == "bill_requested"
        assert waiter_bill_msg["data"]["order_id"] == ready_id
