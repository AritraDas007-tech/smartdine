import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.models.menu import Category, MenuItem
from app.models.order import Order, OrderItem, OrderStatus
from app.models.payment import Payment, PaymentMethod, PaymentStatus
from app.models.restaurant import Restaurant
from app.models.table import SessionStatus, Table, TableSession
from app.models.user import User, UserRole
from app.services.analytics_service import clear_analytics_cache

client = TestClient(app)


@pytest.fixture(scope="module")
def analytics_test_context():
    """Seeds isolated orders and payments for Analytics tests and cleans up afterward."""
    clear_analytics_cache()
    db = SessionLocal()
    created_order_ids = []
    created_session_ids = []
    try:
        rest1 = db.query(Restaurant).filter(Restaurant.slug == "spice-garden").first()
        assert rest1 is not None

        rest2 = db.query(Restaurant).filter(Restaurant.slug == "rest-two").first()
        if not rest2:
            rest2 = Restaurant(name="Second Restaurant", slug="rest-two", currency="INR", is_active=True)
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

        menu_item = db.query(MenuItem).filter(MenuItem.restaurant_id == rest1.id).first()
        if not menu_item:
            cat = Category(restaurant_id=rest1.id, name="Ana Cat", display_order=1)
            db.add(cat)
            db.flush()
            menu_item = MenuItem(
                restaurant_id=rest1.id,
                category_id=cat.id,
                name="Ana Dish",
                price=Decimal("300.00"),
                is_veg=True,
                is_available=True,
                is_active=True,
            )
            db.add(menu_item)
            db.flush()

        session = TableSession(
            restaurant_id=rest1.id,
            table_id=table.id,
            session_token=f"ana_sess_{uuid.uuid4().hex}",
            status=SessionStatus.active,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=3),
        )
        db.add(session)
        db.flush()
        created_session_ids.append(session.id)

        order = Order(
            restaurant_id=rest1.id,
            table_session_id=session.id,
            order_number=f"AN-{uuid.uuid4().hex[:8].upper()}",
            status=OrderStatus.COMPLETED,
            subtotal=Decimal("300.00"),
            tax_amount=Decimal("15.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("315.00"),
        )
        db.add(order)
        db.flush()
        db.add(
            OrderItem(
                restaurant_id=rest1.id,
                order_id=order.id,
                menu_item_id=menu_item.id,
                item_name=menu_item.name,
                unit_price=Decimal("300.00"),
                quantity=3,
                subtotal=Decimal("300.00"),
            )
        )
        db.add(
            Payment(
                restaurant_id=rest1.id,
                order_id=order.id,
                amount=Decimal("315.00"),
                method=PaymentMethod.CARD,
                status=PaymentStatus.PAID,
                paid_at=datetime.now(timezone.utc),
            )
        )
        created_order_ids.append(order.id)
        db.commit()

        def _login(email: str) -> str:
            resp = client.post("/auth/login", json={"email": email, "password": "Password123!"})
            assert resp.status_code == 200
            return resp.json()["access_token"]

        yield {
            "owner": _login("owner@spicegarden.com"),
            "manager": _login("manager@spicegarden.com"),
            "chef": _login("chef@spicegarden.com"),
            "waiter": _login("waiter@spicegarden.com"),
            "cashier": _login("cashier@spicegarden.com"),
            "rest2_manager": _login("manager@resttwo.com"),
            "menu_item_id": menu_item.id,
        }
    finally:
        clear_analytics_cache()
        if created_order_ids:
            db.query(Payment).filter(Payment.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(OrderItem).filter(OrderItem.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(Order).filter(Order.id.in_(created_order_ids)).delete(synchronize_session=False)
        if created_session_ids:
            db.query(TableSession).filter(TableSession.id.in_(created_session_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_analytics_rbac_enforcement(analytics_test_context):
    """Only owner and manager may access analytics endpoints."""
    for allowed in ("owner", "manager"):
        h = {"Authorization": f"Bearer {analytics_test_context[allowed]}"}
        assert client.get("/analytics/dashboard", headers=h).status_code == 200

    for denied in ("chef", "waiter", "cashier"):
        h = {"Authorization": f"Bearer {analytics_test_context[denied]}"}
        assert client.get("/analytics/dashboard", headers=h).status_code == 403
        assert client.get("/analytics/revenue", headers=h).status_code == 403
        assert client.get("/analytics/orders", headers=h).status_code == 403
        assert client.get("/analytics/menu", headers=h).status_code == 403
        assert client.get("/analytics/payments", headers=h).status_code == 403
        assert client.get("/analytics/tables", headers=h).status_code == 403
        assert client.get("/analytics/export", headers=h).status_code == 403

    assert client.get("/analytics/dashboard").status_code == 401


def test_analytics_dashboard_and_aggregates(analytics_test_context):
    """Verifies dashboard KPIs, revenue, orders, menu, payments, and table utilization."""
    clear_analytics_cache()
    headers = {"Authorization": f"Bearer {analytics_test_context['owner']}"}

    dash = client.get("/analytics/dashboard", headers=headers)
    assert dash.status_code == 200
    d_body = dash.json()
    assert Decimal(d_body["todays_revenue"]) >= Decimal("315.00")
    assert d_body["todays_orders"] >= 1
    assert d_body["completed_orders"] >= 1
    assert Decimal(d_body["average_order_value"]) > Decimal("0.00")

    rev = client.get("/analytics/revenue?period=7d", headers=headers)
    assert rev.status_code == 200
    assert len(rev.json()["daily_breakdown"]) == 7
    assert Decimal(rev.json()["total_revenue"]) >= Decimal("315.00")

    orders = client.get("/analytics/orders?period=today", headers=headers)
    assert orders.status_code == 200
    assert len(orders.json()["by_hour"]) == 24
    assert any(s["status"] == "COMPLETED" for s in orders.json()["by_status"])

    menu = client.get("/analytics/menu?period=today", headers=headers)
    assert menu.status_code == 200
    assert any(i["menu_item_id"] == analytics_test_context["menu_item_id"] for i in menu.json()["top_selling_items"])

    payments = client.get("/analytics/payments?period=today", headers=headers)
    assert payments.status_code == 200
    card_row = next(p for p in payments.json()["breakdown"] if p["method"] == "CARD")
    assert Decimal(card_row["total_amount"]) >= Decimal("315.00")

    tables = client.get("/analytics/tables?period=today", headers=headers)
    assert tables.status_code == 200
    assert tables.json()["active_tables"] >= 1


def test_analytics_date_filtering_and_validation(analytics_test_context):
    """Tests period presets and custom date range validation."""
    headers = {"Authorization": f"Bearer {analytics_test_context['manager']}"}
    today = datetime.now(timezone.utc).date().isoformat()

    for period in ("today", "yesterday", "7d", "30d", "monthly"):
        resp = client.get(f"/analytics/revenue?period={period}", headers=headers)
        assert resp.status_code == 200

    custom_ok = client.get(
        f"/analytics/revenue?period=custom&start_date={today}&end_date={today}",
        headers=headers,
    )
    assert custom_ok.status_code == 200
    assert len(custom_ok.json()["daily_breakdown"]) == 1

    # Missing dates for custom -> 400
    assert client.get("/analytics/revenue?period=custom", headers=headers).status_code == 400

    # start_date > end_date -> 400
    assert client.get(
        "/analytics/revenue?period=custom&start_date=2026-12-20&end_date=2026-12-01",
        headers=headers,
    ).status_code == 400


def test_analytics_tenant_isolation(analytics_test_context):
    """Restaurant 2 manager sees zero revenue/orders from restaurant 1."""
    clear_analytics_cache()
    r2_headers = {"Authorization": f"Bearer {analytics_test_context['rest2_manager']}"}

    dash = client.get("/analytics/dashboard", headers=r2_headers).json()
    assert Decimal(dash["todays_revenue"]) == Decimal("0.00")
    assert dash["todays_orders"] == 0

    menu = client.get("/analytics/menu?period=30d", headers=r2_headers).json()
    assert menu["top_selling_items"] == []


def test_analytics_export_csv_and_json(analytics_test_context):
    """Tests CSV and JSON export endpoints."""
    headers = {"Authorization": f"Bearer {analytics_test_context['owner']}"}

    csv_resp = client.get("/analytics/export?format=csv&period=7d", headers=headers)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "Daily Revenue" in csv_resp.text

    json_resp = client.get("/analytics/export?format=json&period=7d", headers=headers)
    assert json_resp.status_code == 200
    assert "application/json" in json_resp.headers["content-type"]
    parsed = json_resp.json()
    assert "summary" in parsed and "revenue" in parsed and "payments" in parsed
