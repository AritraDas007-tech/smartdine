import re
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
from app.models.payment import Invoice, Payment
from app.models.restaurant import Restaurant
from app.models.table import SessionStatus, Table, TableSession
from app.models.user import User, UserRole
from app.services.invoice_service import create_invoice_for_order

client = TestClient(app)


@pytest.fixture(scope="module")
def invoice_test_context():
    """Creates test orders for Invoice generation, printing, PDF download, and RBAC tests."""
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
            cat = Category(restaurant_id=rest1.id, name="Inv Cat", display_order=1)
            db.add(cat)
            db.flush()
            menu_item = MenuItem(
                restaurant_id=rest1.id,
                category_id=cat.id,
                name="Inv Dish",
                price=Decimal("250.00"),
                is_veg=True,
                is_available=True,
                is_active=True,
            )
            db.add(menu_item)
            db.flush()

        session = TableSession(
            restaurant_id=rest1.id,
            table_id=table.id,
            session_token=f"inv_sess_{uuid.uuid4().hex}",
            customer_name="Rohan Verma",
            status=SessionStatus.active,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=3),
        )
        db.add(session)
        db.flush()
        created_session_ids.append(session.id)

        def _make_served_order() -> Order:
            order = Order(
                restaurant_id=rest1.id,
                table_session_id=session.id,
                order_number=f"IN-{uuid.uuid4().hex[:8].upper()}",
                status=OrderStatus.SERVED,
                subtotal=Decimal("250.00"),
                tax_amount=Decimal("12.50"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("262.50"),
            )
            db.add(order)
            db.flush()
            db.add(
                OrderItem(
                    restaurant_id=rest1.id,
                    order_id=order.id,
                    menu_item_id=menu_item.id,
                    item_name=menu_item.name,
                    unit_price=Decimal("250.00"),
                    quantity=1,
                    subtotal=Decimal("250.00"),
                )
            )
            created_order_ids.append(order.id)
            return order

        order1 = _make_served_order()
        order2 = _make_served_order()
        db.commit()

        def _login(email: str) -> str:
            resp = client.post("/auth/login", json={"email": email, "password": "Password123!"})
            assert resp.status_code == 200
            return resp.json()["access_token"]

        yield {
            "cashier": _login("cashier@spicegarden.com"),
            "manager": _login("manager@spicegarden.com"),
            "owner": _login("owner@spicegarden.com"),
            "waiter": _login("waiter@spicegarden.com"),
            "chef": _login("chef@spicegarden.com"),
            "rest2_manager": _login("manager@resttwo.com"),
            "order1_id": order1.id,
            "order2_id": order2.id,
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


def test_invoice_generation_sequential_numbering_and_duplicate_prevention(invoice_test_context):
    """
    Tests sequential `INV-YYYY-000001` numbering across consecutive payments
    and prevents duplicate invoice creation for the same order.
    """
    headers = {"Authorization": f"Bearer {invoice_test_context['cashier']}"}

    pay1 = client.post(
        f"/cashier/orders/{invoice_test_context['order1_id']}/payment",
        headers=headers,
        json={"method": "Cash"},
    )
    assert pay1.status_code == 200, pay1.text
    inv1 = pay1.json()["invoice"]
    assert re.match(r"^INV-\d{4}-\d{6}$", inv1["invoice_number"])
    assert inv1["restaurant_name"] == "Spice Garden Kitchen"
    assert inv1["restaurant_gstin"]
    assert inv1["customer_name"] == "Rohan Verma"
    assert inv1["cashier_name"] == "Sunita Rao"
    assert inv1["payment_method"] == "CASH"
    assert inv1["payment_status"] == "PAID"

    # Second payment generates next sequential invoice number
    pay2 = client.post(
        f"/cashier/orders/{invoice_test_context['order2_id']}/payment",
        headers=headers,
        json={"method": "Card"},
    )
    assert pay2.status_code == 200
    inv2 = pay2.json()["invoice"]
    seq1 = int(inv1["invoice_number"].split("-")[-1])
    seq2 = int(inv2["invoice_number"].split("-")[-1])
    assert seq2 == seq1 + 1

    # Duplicate invoice prevention at service level and API level
    assert client.post(
        f"/cashier/orders/{invoice_test_context['order1_id']}/payment",
        headers=headers,
        json={"method": "Cash"},
    ).status_code == 400

    db = SessionLocal()
    try:
        order1 = db.get(Order, invoice_test_context["order1_id"])
        with pytest.raises(ValueError, match="already exists"):
            create_invoice_for_order(
                db=db,
                order=order1,
                subtotal=Decimal("250.00"),
                cgst_amount=Decimal("6.25"),
                sgst_amount=Decimal("6.25"),
                discount_amount=Decimal("0.00"),
                grand_total=Decimal("262.50"),
            )
    finally:
        db.close()


def test_invoice_retrieval_print_and_pdf_download(invoice_test_context):
    """Tests GET /cashier/invoices, /invoices/{id}, /invoices/{id}/print, and /invoices/{id}/download."""
    headers = {"Authorization": f"Bearer {invoice_test_context['cashier']}"}

    list_resp = client.get("/cashier/invoices", headers=headers)
    assert list_resp.status_code == 200
    invoices = list_resp.json()
    target = next(i for i in invoices if i["order_id"] == invoice_test_context["order1_id"])
    inv_id = target["id"]

    # Detail
    detail_resp = client.get(f"/cashier/invoices/{inv_id}", headers=headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["invoice_number"] == target["invoice_number"]
    assert len(detail_resp.json()["items"]) == 1

    # Print HTML
    print_resp = client.get(f"/cashier/invoices/{inv_id}/print", headers=headers)
    assert print_resp.status_code == 200
    assert "text/html" in print_resp.headers["content-type"]
    assert target["invoice_number"] in print_resp.text
    assert "@media print" in print_resp.text

    # Download PDF
    pdf_resp = client.get(f"/cashier/invoices/{inv_id}/download", headers=headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-1.4")
    assert b"%%EOF" in pdf_resp.content


def test_invoice_rbac_and_tenant_isolation(invoice_test_context):
    """Only cashier, manager, owner may access invoices; cross-tenant access returns 404."""
    cashier_headers = {"Authorization": f"Bearer {invoice_test_context['cashier']}"}
    inv_id = next(
        i["id"]
        for i in client.get("/cashier/invoices", headers=cashier_headers).json()
        if i["order_id"] == invoice_test_context["order1_id"]
    )

    for role in ("cashier", "manager", "owner"):
        h = {"Authorization": f"Bearer {invoice_test_context[role]}"}
        assert client.get(f"/cashier/invoices/{inv_id}", headers=h).status_code == 200

    for denied in ("waiter", "chef"):
        h = {"Authorization": f"Bearer {invoice_test_context[denied]}"}
        assert client.get("/cashier/invoices", headers=h).status_code == 403
        assert client.get(f"/cashier/invoices/{inv_id}", headers=h).status_code == 403
        assert client.get(f"/cashier/invoices/{inv_id}/print", headers=h).status_code == 403
        assert client.get(f"/cashier/invoices/{inv_id}/download", headers=h).status_code == 403

    r2_headers = {"Authorization": f"Bearer {invoice_test_context['rest2_manager']}"}
    assert client.get(f"/cashier/invoices/{inv_id}", headers=r2_headers).status_code == 404
    assert client.get(f"/cashier/invoices/{inv_id}/print", headers=r2_headers).status_code == 404
    assert client.get(f"/cashier/invoices/{inv_id}/download", headers=r2_headers).status_code == 404
