import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import jwt
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.models.menu import Category, MenuItem
from app.models.order import Order, OrderItem, OrderStatus
from app.models.restaurant import Restaurant
from app.models.table import SessionStatus, Table, TableSession
from app.models.user import User, UserRole
from app.services.websocket_manager import ws_manager

client = TestClient(app)


@pytest.fixture(scope="module")
def ws_test_context():
    """Creates test users across two restaurants, a table session, and an order."""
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

        table = db.query(Table).filter(Table.restaurant_id == rest1.id).first()
        assert table is not None

        menu_item = db.query(MenuItem).filter(MenuItem.restaurant_id == rest1.id).first()
        if not menu_item:
            cat = Category(restaurant_id=rest1.id, name="WS Cat", display_order=1)
            db.add(cat)
            db.flush()
            menu_item = MenuItem(
                restaurant_id=rest1.id,
                category_id=cat.id,
                name="WS Dish",
                price=Decimal("120.00"),
                is_veg=True,
                is_available=True,
                is_active=True,
            )
            db.add(menu_item)
            db.flush()

        session = TableSession(
            restaurant_id=rest1.id,
            table_id=table.id,
            session_token=f"ws_sess_{uuid.uuid4().hex}",
            status=SessionStatus.active,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=3),
        )
        db.add(session)
        db.flush()
        created_session_ids.append(session.id)

        order = Order(
            restaurant_id=rest1.id,
            table_session_id=session.id,
            order_number=f"WS-{uuid.uuid4().hex[:8].upper()}",
            status=OrderStatus.PLACED,
            subtotal=Decimal("120.00"),
            tax_amount=Decimal("6.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("126.00"),
        )
        db.add(order)
        db.flush()
        db.add(
            OrderItem(
                restaurant_id=rest1.id,
                order_id=order.id,
                menu_item_id=menu_item.id,
                item_name=menu_item.name,
                unit_price=Decimal("120.00"),
                quantity=1,
                subtotal=Decimal("120.00"),
            )
        )
        created_order_ids.append(order.id)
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
            "rest1_id": rest1.id,
            "rest2_id": rest2.id,
            "session_id": session.id,
            "order_id": order.id,
            "chef": _login("chef@spicegarden.com"),
            "manager": _login("manager@spicegarden.com"),
            "waiter": _login("waiter@spicegarden.com"),
            "owner": _login("owner@spicegarden.com"),
            "rest2_manager": _login("manager@resttwo.com"),
            "customer": customer_token,
        }
    finally:
        if created_order_ids:
            db.query(OrderItem).filter(OrderItem.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(Order).filter(Order.id.in_(created_order_ids)).delete(synchronize_session=False)
        if created_session_ids:
            db.query(TableSession).filter(TableSession.id.in_(created_session_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_ws_successful_connections_and_heartbeat(ws_test_context):
    """All groups connect with valid tokens, handle ping/pong, and clean up on disconnect."""
    rest1_id = ws_test_context["rest1_id"]
    session_id = ws_test_context["session_id"]

    with client.websocket_connect(f"/ws/kitchen?token={ws_test_context['chef']}") as ws_k:
        assert ws_manager.get_group_connection_count(rest1_id, "kitchen") == 1
        ws_k.send_json({"type": "ping"})
        pong = ws_k.receive_json()
        assert pong["event"] == "pong"

    assert ws_manager.get_group_connection_count(rest1_id, "kitchen") == 0

    with client.websocket_connect(f"/ws/waiter?token={ws_test_context['waiter']}") as ws_w:
        assert ws_manager.get_group_connection_count(rest1_id, "waiter") == 1
        ws_w.send_text("ping")
        assert ws_w.receive_json()["event"] == "pong"

    assert ws_manager.get_group_connection_count(rest1_id, "waiter") == 0

    with client.websocket_connect(f"/ws/admin?token={ws_test_context['owner']}"):
        assert ws_manager.get_group_connection_count(rest1_id, "admin") == 1

    assert ws_manager.get_group_connection_count(rest1_id, "admin") == 0

    with client.websocket_connect(f"/ws/customer?token={ws_test_context['customer']}"):
        assert ws_manager.get_session_connection_count(rest1_id, session_id) == 1

    assert ws_manager.get_session_connection_count(rest1_id, session_id) == 0


def test_ws_authentication_and_role_failures(ws_test_context):
    """Unauthorized, invalid-token, and wrong-role WebSocket connections are rejected."""
    # Missing token
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/kitchen"):
            pass

    # Invalid/tampered token
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/kitchen?token=not.a.valid.jwt"):
            pass

    # Waiter cannot connect to kitchen WebSocket
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/kitchen?token={ws_test_context['waiter']}"):
            pass

    # Customer session token cannot connect to staff WebSocket
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/kitchen?token={ws_test_context['customer']}"):
            pass

    # Staff access token cannot connect to customer WebSocket
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/customer?token={ws_test_context['chef']}"):
            pass


def test_ws_broadcast_delivery_tenant_isolation_and_multiple_clients(ws_test_context):
    """
    Verifies:
    1. Multiple simultaneous clients in the same restaurant receive Kitchen API broadcasts.
    2. Clients in another restaurant (rest2) do NOT receive restaurant 1 broadcasts.
    3. Customer session receives `order_status_changed` and waiter receives `order_ready`/`order_served`.
    """
    chef_headers = {"Authorization": f"Bearer {ws_test_context['chef']}"}
    order_id = ws_test_context["order_id"]
    rest1_id = ws_test_context["rest1_id"]
    rest2_id = ws_test_context["rest2_id"]

    with (
        client.websocket_connect(f"/ws/kitchen?token={ws_test_context['chef']}") as ws_chef,
        client.websocket_connect(f"/ws/kitchen?token={ws_test_context['manager']}") as ws_mgr,
        client.websocket_connect(f"/ws/waiter?token={ws_test_context['waiter']}") as ws_waiter,
        client.websocket_connect(f"/ws/customer?token={ws_test_context['customer']}") as ws_cust,
        client.websocket_connect(f"/ws/kitchen?token={ws_test_context['rest2_manager']}") as ws_r2,
    ):
        assert ws_manager.get_group_connection_count(rest1_id, "kitchen") == 2
        assert ws_manager.get_group_connection_count(rest2_id, "kitchen") == 1

        # 1. PLACED -> ACCEPTED
        resp_accept = client.post(f"/kitchen/orders/{order_id}/accept", headers=chef_headers)
        assert resp_accept.status_code == 200

        assert ws_chef.receive_json()["event"] == "order_accepted"
        assert ws_mgr.receive_json()["event"] == "order_accepted"
        cust_msg = ws_cust.receive_json()
        assert cust_msg["event"] == "order_status_changed"
        assert cust_msg["data"]["status"] == "ACCEPTED"

        # 2. ACCEPTED -> PREPARING
        resp_prep = client.post(f"/kitchen/orders/{order_id}/preparing", headers=chef_headers)
        assert resp_prep.status_code == 200

        assert ws_chef.receive_json()["event"] == "order_preparing"
        assert ws_mgr.receive_json()["event"] == "order_preparing"
        assert ws_cust.receive_json()["data"]["status"] == "PREPARING"

        # 3. PREPARING -> READY (notifies kitchen, waiter, and customer)
        resp_ready = client.post(f"/kitchen/orders/{order_id}/ready", headers=chef_headers)
        assert resp_ready.status_code == 200

        assert ws_chef.receive_json()["event"] == "order_ready"
        assert ws_mgr.receive_json()["event"] == "order_ready"
        assert ws_waiter.receive_json()["event"] == "order_ready"
        assert ws_cust.receive_json()["data"]["status"] == "READY"

        # 4. READY -> SERVED (notifies waiter and customer)
        resp_serve = client.post(f"/kitchen/orders/{order_id}/serve", headers=chef_headers)
        assert resp_serve.status_code == 200

        assert ws_waiter.receive_json()["event"] == "order_served"
        assert ws_cust.receive_json()["data"]["status"] == "SERVED"

        # Confirm rest2 manager received zero broadcasts from rest1 (probe via ping -> pong directly)
        ws_r2.send_json({"type": "ping"})
        r2_next = ws_r2.receive_json()
        assert r2_next["event"] == "pong"

    # All sockets closed -> connection counts cleaned up
    assert ws_manager.get_group_connection_count(rest1_id, "kitchen") == 0
    assert ws_manager.get_group_connection_count(rest1_id, "waiter") == 0
    assert ws_manager.get_group_connection_count(rest2_id, "kitchen") == 0
