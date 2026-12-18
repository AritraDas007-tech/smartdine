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
from app.models.table import SessionStatus, Table, TableSession
from app.models.user import User, UserRole

client = TestClient(app)


@pytest.fixture(scope="module")
def kitchen_test_context():
    """
    Ensures test users across roles/restaurants and sample orders exist,
    and cleans up created orders/sessions after module tests finish.
    """
    db = SessionLocal()
    created_order_ids = []
    created_session_ids = []
    try:
        rest1 = db.query(Restaurant).filter(Restaurant.slug == "spice-garden").first()
        assert rest1 is not None, "Seeded restaurant 'spice-garden' must exist"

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
        assert table is not None, "Seeded table must exist"

        menu_item = db.query(MenuItem).filter(MenuItem.restaurant_id == rest1.id).first()
        if not menu_item:
            cat = Category(restaurant_id=rest1.id, name="Test Cat", display_order=1)
            db.add(cat)
            db.flush()
            menu_item = MenuItem(
                restaurant_id=rest1.id,
                category_id=cat.id,
                name="Test Dish",
                price=Decimal("100.00"),
                is_veg=True,
                is_available=True,
                is_active=True,
            )
            db.add(menu_item)
            db.flush()

        session = TableSession(
            restaurant_id=rest1.id,
            table_id=table.id,
            session_token=f"sess_{uuid.uuid4().hex}",
            status=SessionStatus.active,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=3),
        )
        db.add(session)
        db.flush()
        created_session_ids.append(session.id)

        def _make_order(status: OrderStatus, notes: str) -> Order:
            order = Order(
                restaurant_id=rest1.id,
                table_session_id=session.id,
                order_number=f"KD-{uuid.uuid4().hex[:8].upper()}",
                status=status,
                subtotal=Decimal("200.00"),
                tax_amount=Decimal("10.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("210.00"),
                special_notes=notes,
            )
            db.add(order)
            db.flush()
            db.add(
                OrderItem(
                    restaurant_id=rest1.id,
                    order_id=order.id,
                    menu_item_id=menu_item.id,
                    item_name=menu_item.name,
                    unit_price=Decimal("100.00"),
                    quantity=2,
                    subtotal=Decimal("200.00"),
                    selected_modifiers=[{"name": "Extra Spicy", "price_delta": "0.00"}],
                )
            )
            created_order_ids.append(order.id)
            return order

        placed_order = _make_order(OrderStatus.PLACED, "No onions")
        served_order = _make_order(OrderStatus.SERVED, "Already served")
        cancelled_order = _make_order(OrderStatus.CANCELLED, "Cancelled by customer")
        db.commit()

        def _login(email: str) -> str:
            resp = client.post("/auth/login", json={"email": email, "password": "Password123!"})
            assert resp.status_code == 200, f"Login failed for {email}: {resp.text}"
            return resp.json()["access_token"]

        # Simulated customer session JWT (not a staff access token)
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
            "chef": _login("chef@spicegarden.com"),
            "manager": _login("manager@spicegarden.com"),
            "waiter": _login("waiter@spicegarden.com"),
            "owner": _login("owner@spicegarden.com"),
            "cashier": _login("cashier@spicegarden.com"),
            "rest2_manager": _login("manager@resttwo.com"),
            "customer": customer_token,
            "placed_order_id": placed_order.id,
            "served_order_id": served_order.id,
            "cancelled_order_id": cancelled_order.id,
            "table_number": table.table_number,
        }
    finally:
        # Clean up test orders and session
        if created_order_ids:
            db.query(OrderItem).filter(OrderItem.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(Order).filter(Order.id.in_(created_order_ids)).delete(synchronize_session=False)
        if created_session_ids:
            db.query(TableSession).filter(TableSession.id.in_(created_session_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_list_active_kitchen_orders(kitchen_test_context):
    """Chef and manager can list active kitchen orders; non-active orders are excluded."""
    chef_headers = {"Authorization": f"Bearer {kitchen_test_context['chef']}"}
    manager_headers = {"Authorization": f"Bearer {kitchen_test_context['manager']}"}

    resp = client.get("/kitchen/orders", headers=chef_headers)
    assert resp.status_code == 200
    orders = resp.json()

    returned_ids = {o["id"] for o in orders}
    assert kitchen_test_context["placed_order_id"] in returned_ids
    assert kitchen_test_context["served_order_id"] not in returned_ids
    assert kitchen_test_context["cancelled_order_id"] not in returned_ids

    placed_item = next(o for o in orders if o["id"] == kitchen_test_context["placed_order_id"])
    assert placed_item["table_number"] == kitchen_test_context["table_number"]
    assert placed_item["status"] == "PLACED"
    assert len(placed_item["items"]) == 1

    # Manager can also list and filter by status
    filtered_resp = client.get("/kitchen/orders?status=PLACED", headers=manager_headers)
    assert filtered_resp.status_code == 200
    assert all(o["status"] == "PLACED" for o in filtered_resp.json())

    # Filtering by a non-kitchen status is rejected
    bad_filter_resp = client.get("/kitchen/orders?status=SERVED", headers=chef_headers)
    assert bad_filter_resp.status_code == 400


def test_kitchen_status_transitions_success(kitchen_test_context):
    """Valid sequence: PLACED -> ACCEPTED -> PREPARING -> READY."""
    chef_headers = {"Authorization": f"Bearer {kitchen_test_context['chef']}"}
    manager_headers = {"Authorization": f"Bearer {kitchen_test_context['manager']}"}
    order_id = kitchen_test_context["placed_order_id"]

    # 1. Accept (PLACED -> ACCEPTED)
    accept_resp = client.post(f"/kitchen/orders/{order_id}/accept", headers=chef_headers)
    assert accept_resp.status_code == 200
    assert accept_resp.json()["status"] == "ACCEPTED"

    # 2. Preparing (ACCEPTED -> PREPARING) by manager
    prep_resp = client.post(f"/kitchen/orders/{order_id}/preparing", headers=manager_headers)
    assert prep_resp.status_code == 200
    assert prep_resp.json()["status"] == "PREPARING"

    # 3. Ready (PREPARING -> READY) by chef
    ready_resp = client.post(f"/kitchen/orders/{order_id}/ready", headers=chef_headers)
    assert ready_resp.status_code == 200
    assert ready_resp.json()["status"] == "READY"


def test_kitchen_invalid_status_transitions(kitchen_test_context):
    """Skipping states or transitioning from terminal/invalid states must fail with 400."""
    chef_headers = {"Authorization": f"Bearer {kitchen_test_context['chef']}"}
    # placed_order_id is now READY after previous test; cancelled_order_id is CANCELLED
    ready_order_id = kitchen_test_context["placed_order_id"]
    cancelled_order_id = kitchen_test_context["cancelled_order_id"]

    # Cannot accept a READY or CANCELLED order
    assert client.post(f"/kitchen/orders/{ready_order_id}/accept", headers=chef_headers).status_code == 400
    assert client.post(f"/kitchen/orders/{cancelled_order_id}/accept", headers=chef_headers).status_code == 400
    assert client.post(f"/kitchen/orders/{cancelled_order_id}/preparing", headers=chef_headers).status_code == 400
    assert client.post(f"/kitchen/orders/{cancelled_order_id}/ready", headers=chef_headers).status_code == 400


def test_kitchen_rbac_denied_roles(kitchen_test_context):
    """Waiters, customers, owners, and cashiers cannot access or update kitchen orders."""
    order_id = kitchen_test_context["placed_order_id"]

    # Waiter denied on all kitchen endpoints
    waiter_headers = {"Authorization": f"Bearer {kitchen_test_context['waiter']}"}
    assert client.get("/kitchen/orders", headers=waiter_headers).status_code == 403
    assert client.post(f"/kitchen/orders/{order_id}/accept", headers=waiter_headers).status_code == 403
    assert client.post(f"/kitchen/orders/{order_id}/preparing", headers=waiter_headers).status_code == 403
    assert client.post(f"/kitchen/orders/{order_id}/ready", headers=waiter_headers).status_code == 403
    assert client.post(f"/kitchen/orders/{order_id}/serve", headers=waiter_headers).status_code == 403

    # Owner and cashier denied (only chef and manager may update order status)
    for role in ("owner", "cashier"):
        headers = {"Authorization": f"Bearer {kitchen_test_context[role]}"}
        assert client.post(f"/kitchen/orders/{order_id}/accept", headers=headers).status_code == 403
        assert client.post(f"/kitchen/orders/{order_id}/preparing", headers=headers).status_code == 403
        assert client.post(f"/kitchen/orders/{order_id}/ready", headers=headers).status_code == 403
        assert client.post(f"/kitchen/orders/{order_id}/serve", headers=headers).status_code == 403

    # Customer session token and unauthenticated requests denied (401)
    customer_headers = {"Authorization": f"Bearer {kitchen_test_context['customer']}"}
    assert client.get("/kitchen/orders", headers=customer_headers).status_code == 401
    assert client.post(f"/kitchen/orders/{order_id}/accept", headers=customer_headers).status_code == 401
    assert client.get("/kitchen/orders").status_code == 401


def test_kitchen_cross_restaurant_isolation(kitchen_test_context):
    """Manager from another restaurant cannot view or mutate restaurant 1 orders."""
    r2_headers = {"Authorization": f"Bearer {kitchen_test_context['rest2_manager']}"}
    order_id = kitchen_test_context["placed_order_id"]

    list_resp = client.get("/kitchen/orders", headers=r2_headers)
    assert list_resp.status_code == 200
    assert all(o["id"] != order_id for o in list_resp.json())

    assert client.post(f"/kitchen/orders/{order_id}/accept", headers=r2_headers).status_code == 404
    assert client.post(f"/kitchen/orders/{order_id}/preparing", headers=r2_headers).status_code == 404
    assert client.post(f"/kitchen/orders/{order_id}/ready", headers=r2_headers).status_code == 404
