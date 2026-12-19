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
from app.models.payment import Invoice, Payment
from app.models.restaurant import Restaurant
from app.models.table import SessionStatus, Table, TableSession
from app.models.user import User, UserRole

client = TestClient(app)


@pytest.fixture(scope="module")
def cashier_test_context():
    """Creates test orders/sessions for Cashier & Billing tests and cleans up afterward."""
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

        menu_item = db.query(MenuItem).filter(MenuItem.restaurant_id == rest1.id).first()
        if not menu_item:
            cat = Category(restaurant_id=rest1.id, name="Cashier Cat", display_order=1)
            db.add(cat)
            db.flush()
            menu_item = MenuItem(
                restaurant_id=rest1.id,
                category_id=cat.id,
                name="Cashier Dish",
                price=Decimal("200.00"),
                is_veg=True,
                is_available=True,
                is_active=True,
            )
            db.add(menu_item)
            db.flush()

        session = TableSession(
            restaurant_id=rest1.id,
            table_id=table.id,
            session_token=f"c_sess_{uuid.uuid4().hex}",
            customer_name="Sneha Kapoor",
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
                order_number=f"CS-{uuid.uuid4().hex[:8].upper()}",
                status=status_val,
                subtotal=Decimal("200.00"),
                tax_amount=Decimal("10.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("210.00"),
            )
            db.add(order)
            db.flush()
            db.add(
                OrderItem(
                    restaurant_id=rest1.id,
                    order_id=order.id,
                    menu_item_id=menu_item.id,
                    item_name=menu_item.name,
                    unit_price=Decimal("200.00"),
                    quantity=1,
                    subtotal=Decimal("200.00"),
                )
            )
            created_order_ids.append(order.id)
            return order

        served_order = _make_order(OrderStatus.SERVED)
        ready_order = _make_order(OrderStatus.READY)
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
            "cashier": _login("cashier@spicegarden.com"),
            "manager": _login("manager@spicegarden.com"),
            "owner": _login("owner@spicegarden.com"),
            "waiter": _login("waiter@spicegarden.com"),
            "chef": _login("chef@spicegarden.com"),
            "rest2_manager": _login("manager@resttwo.com"),
            "customer": customer_token,
            "served_order_id": served_order.id,
            "ready_order_id": ready_order.id,
        }
    finally:
        if created_order_ids:
            db.query(Invoice).filter(Invoice.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(Payment).filter(Payment.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(OrderItem).filter(OrderItem.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(Order).filter(Order.id.in_(created_order_ids)).delete(synchronize_session=False)
        if created_session_ids:
            db.query(TableSession).filter(TableSession.id.in_(created_session_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_cashier_rbac_enforcement(cashier_test_context):
    """Only cashier, manager, and owner may access cashier endpoints."""
    served_id = cashier_test_context["served_order_id"]

    for role in ("cashier", "manager", "owner"):
        headers = {"Authorization": f"Bearer {cashier_test_context[role]}"}
        assert client.get("/cashier/dashboard", headers=headers).status_code == 200
        assert client.get("/cashier/orders", headers=headers).status_code == 200
        assert client.get(f"/cashier/orders/{served_id}", headers=headers).status_code == 200
        assert client.get("/cashier/payments", headers=headers).status_code == 200
        assert client.get("/cashier/invoices", headers=headers).status_code == 200

    for denied_role in ("waiter", "chef"):
        headers = {"Authorization": f"Bearer {cashier_test_context[denied_role]}"}
        assert client.get("/cashier/dashboard", headers=headers).status_code == 403
        assert client.get("/cashier/orders", headers=headers).status_code == 403
        assert client.post(f"/cashier/orders/{served_id}/generate-bill", headers=headers).status_code == 403
        assert client.post(
            f"/cashier/orders/{served_id}/payment",
            headers=headers,
            json={"method": "Cash"},
        ).status_code == 403

    cust_headers = {"Authorization": f"Bearer {cashier_test_context['customer']}"}
    assert client.get("/cashier/dashboard", headers=cust_headers).status_code == 401
    assert client.get("/cashier/dashboard").status_code == 401


def test_cashier_tenant_isolation(cashier_test_context):
    """Restaurant 2 manager cannot view or bill restaurant 1 orders."""
    r2_headers = {"Authorization": f"Bearer {cashier_test_context['rest2_manager']}"}
    served_id = cashier_test_context["served_order_id"]

    orders_resp = client.get("/cashier/orders", headers=r2_headers)
    assert orders_resp.status_code == 200
    assert all(o["id"] != served_id for o in orders_resp.json())

    assert client.get(f"/cashier/orders/{served_id}", headers=r2_headers).status_code == 404
    assert client.post(f"/cashier/orders/{served_id}/generate-bill", headers=r2_headers).status_code == 404
    assert client.post(
        f"/cashier/orders/{served_id}/payment",
        headers=r2_headers,
        json={"method": "UPI"},
    ).status_code == 404


def test_cashier_rejects_non_served_orders_and_bad_method(cashier_test_context):
    """Only SERVED orders can be billed/paid, and only Cash/Card/UPI are accepted."""
    headers = {"Authorization": f"Bearer {cashier_test_context['cashier']}"}
    ready_id = cashier_test_context["ready_order_id"]
    served_id = cashier_test_context["served_order_id"]

    assert client.post(f"/cashier/orders/{ready_id}/generate-bill", headers=headers).status_code == 400
    assert client.post(
        f"/cashier/orders/{ready_id}/payment",
        headers=headers,
        json={"method": "Cash"},
    ).status_code == 400

    # Unsupported method rejected (422)
    assert client.post(
        f"/cashier/orders/{served_id}/payment",
        headers=headers,
        json={"method": "RAZORPAY"},
    ).status_code == 422


def test_cashier_bill_payment_invoice_completion_and_websocket(cashier_test_context):
    """
    Tests:
    1. Generate bill for SERVED order (creates PENDING payment, calculates CGST/SGST/discount/total).
    2. Process dummy UPI payment (transitions PENDING -> PAID, generates Invoice, marks Order COMPLETED).
    3. Broadcasts `payment_completed` and `order_completed` to admin, waiter, and customer WebSockets.
    4. Payment & invoice appear in `/cashier/payments` and `/cashier/invoices` and `/cashier/dashboard`.
    """
    headers = {"Authorization": f"Bearer {cashier_test_context['cashier']}"}
    served_id = cashier_test_context["served_order_id"]

    # 1. Generate bill with 10.00 discount
    bill_resp = client.post(
        f"/cashier/orders/{served_id}/generate-bill",
        headers=headers,
        json={"discount_amount": "10.00"},
    )
    assert bill_resp.status_code == 200
    bill = bill_resp.json()
    assert bill["payment_status"] == "PENDING"
    assert Decimal(bill["subtotal"]) == Decimal("200.00")
    assert Decimal(bill["tax_amount"]) == Decimal("10.00")
    assert Decimal(bill["cgst_amount"]) == Decimal("5.00")
    assert Decimal(bill["sgst_amount"]) == Decimal("5.00")
    assert Decimal(bill["discount_amount"]) == Decimal("10.00")
    assert Decimal(bill["grand_total"]) == Decimal("200.00")

    # 2. Process payment with WebSocket listeners connected
    with (
        client.websocket_connect(f"/ws/admin?token={cashier_test_context['cashier']}") as ws_admin,
        client.websocket_connect(f"/ws/waiter?token={cashier_test_context['waiter']}") as ws_waiter,
        client.websocket_connect(f"/ws/customer?token={cashier_test_context['customer']}") as ws_cust,
    ):
        pay_resp = client.post(
            f"/cashier/orders/{served_id}/payment",
            headers=headers,
            json={"method": "UPI", "discount_amount": "10.00"},
        )
        assert pay_resp.status_code == 200, pay_resp.text
        data = pay_resp.json()

        assert data["order"]["status"] == "COMPLETED"
        assert data["payment"]["status"] == "PAID"
        assert data["payment"]["method"] == "UPI"
        assert data["payment"]["paid_at"] is not None
        assert data["payment"]["cashier_id"] is not None
        assert data["invoice"]["invoice_number"].startswith("INV-")
        assert Decimal(data["invoice"]["grand_total"]) == Decimal("200.00")

        # Verify WebSocket events
        assert ws_admin.receive_json()["event"] == "payment_completed"
        assert ws_admin.receive_json()["event"] == "order_completed"
        assert ws_waiter.receive_json()["event"] == "payment_completed"
        assert ws_waiter.receive_json()["event"] == "order_completed"
        assert ws_cust.receive_json()["event"] == "payment_completed"
        assert ws_cust.receive_json()["event"] == "order_completed"

    # 3. Duplicate payment rejected
    assert client.post(
        f"/cashier/orders/{served_id}/payment",
        headers=headers,
        json={"method": "Cash"},
    ).status_code == 400

    # 4. Dashboard, payments, and invoices reflect completed transaction
    dash = client.get("/cashier/dashboard", headers=headers).json()
    assert dash["completed_orders"] >= 1
    assert dash["paid_today"] >= 1
    assert Decimal(dash["revenue_today"]) >= Decimal("200.00")

    payments = client.get("/cashier/payments", headers=headers).json()
    assert any(p["order_id"] == served_id and p["status"] == "PAID" for p in payments)

    invoices = client.get("/cashier/invoices", headers=headers).json()
    assert any(i["order_id"] == served_id and i["payment_method"] == "UPI" for i in invoices)
