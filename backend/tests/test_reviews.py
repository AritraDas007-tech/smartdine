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
from app.models.review import Review
from app.models.table import SessionStatus, Table, TableSession
from app.models.user import User, UserRole
from app.services.analytics_service import clear_analytics_cache

client = TestClient(app)


@pytest.fixture(scope="module")
def reviews_test_context():
    """Creates completed and non-completed orders for Review tests and cleans up afterward."""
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
            cat = Category(restaurant_id=rest1.id, name="Rev Cat", display_order=1)
            db.add(cat)
            db.flush()
            menu_item = MenuItem(
                restaurant_id=rest1.id,
                category_id=cat.id,
                name="Rev Dish",
                price=Decimal("150.00"),
                is_veg=True,
                is_available=True,
                is_active=True,
            )
            db.add(menu_item)
            db.flush()

        session = TableSession(
            restaurant_id=rest1.id,
            table_id=table.id,
            session_token=f"rev_sess_{uuid.uuid4().hex}",
            customer_name="Ananya Roy",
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
                order_number=f"RV-{uuid.uuid4().hex[:8].upper()}",
                status=status_val,
                subtotal=Decimal("150.00"),
                tax_amount=Decimal("7.50"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("157.50"),
            )
            db.add(order)
            db.flush()
            db.add(
                OrderItem(
                    restaurant_id=rest1.id,
                    order_id=order.id,
                    menu_item_id=menu_item.id,
                    item_name=menu_item.name,
                    unit_price=Decimal("150.00"),
                    quantity=1,
                    subtotal=Decimal("150.00"),
                )
            )
            created_order_ids.append(order.id)
            return order

        completed_1 = _make_order(OrderStatus.COMPLETED)
        completed_2 = _make_order(OrderStatus.COMPLETED)
        served_only = _make_order(OrderStatus.SERVED)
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
            "owner": _login("owner@spicegarden.com"),
            "manager": _login("manager@spicegarden.com"),
            "waiter": _login("waiter@spicegarden.com"),
            "chef": _login("chef@spicegarden.com"),
            "cashier": _login("cashier@spicegarden.com"),
            "rest2_manager": _login("manager@resttwo.com"),
            "customer": customer_token,
            "completed_1_id": completed_1.id,
            "completed_2_id": completed_2.id,
            "served_only_id": served_only.id,
        }
    finally:
        clear_analytics_cache()
        if created_order_ids:
            db.query(Review).filter(Review.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(OrderItem).filter(OrderItem.order_id.in_(created_order_ids)).delete(synchronize_session=False)
            db.query(Order).filter(Order.id.in_(created_order_ids)).delete(synchronize_session=False)
        if created_session_ids:
            db.query(TableSession).filter(TableSession.id.in_(created_session_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_submit_review_and_duplicate_prevention(reviews_test_context):
    """Customer can submit a 1-5 star review for a COMPLETED order once; duplicates are rejected."""
    cust_headers = {"Authorization": f"Bearer {reviews_test_context['customer']}"}
    order1_id = reviews_test_context["completed_1_id"]
    served_id = reviews_test_context["served_only_id"]

    # Cannot review non-COMPLETED order
    assert client.post(
        "/reviews",
        headers=cust_headers,
        json={"order_id": served_id, "rating": 5, "comment": "Too early"},
    ).status_code == 400

    # Valid review submission
    resp = client.post(
        "/reviews",
        headers=cust_headers,
        json={"order_id": order1_id, "rating": 5, "comment": "Delicious food and quick service!"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["rating"] == 5
    assert body["skipped"] is False
    assert body["customer_name"] == "Ananya Roy"

    # Duplicate review or skip for same order rejected
    assert client.post(
        "/reviews",
        headers=cust_headers,
        json={"order_id": order1_id, "rating": 4},
    ).status_code == 400
    assert client.post(
        "/reviews/skip",
        headers=cust_headers,
        json={"order_id": order1_id},
    ).status_code == 400


def test_skip_review(reviews_test_context):
    """Customer can skip reviewing a COMPLETED order; skipped=True is persisted."""
    cust_headers = {"Authorization": f"Bearer {reviews_test_context['customer']}"}
    order2_id = reviews_test_context["completed_2_id"]

    resp = client.post(
        "/reviews/skip",
        headers=cust_headers,
        json={"order_id": order2_id},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["skipped"] is True
    assert body["rating"] is None

    # Duplicate skip rejected
    assert client.post(
        "/reviews/skip",
        headers=cust_headers,
        json={"order_id": order2_id},
    ).status_code == 400


def test_reviews_summary_and_analytics_integration(reviews_test_context):
    """Verifies /reviews/summary and /analytics/dashboard review metrics."""
    clear_analytics_cache()
    headers = {"Authorization": f"Bearer {reviews_test_context['owner']}"}

    sum_resp = client.get("/reviews/summary", headers=headers)
    assert sum_resp.status_code == 200
    s = sum_resp.json()
    assert s["total_reviews"] >= 1
    assert s["total_skipped"] >= 1
    assert Decimal(s["average_rating"]) > Decimal("0.00")
    assert Decimal(s["review_rate"]) > Decimal("0.00")

    dash_resp = client.get("/analytics/dashboard", headers=headers)
    assert dash_resp.status_code == 200
    d = dash_resp.json()
    assert d["total_reviews"] == s["total_reviews"]
    assert d["skipped_reviews"] == s["total_skipped"]
    assert Decimal(d["average_rating"]) == Decimal(s["average_rating"])
    assert Decimal(d["review_rate"]) == Decimal(s["review_rate"])


def test_reviews_rbac_and_tenant_isolation(reviews_test_context):
    """Only owner and manager may view, filter, or delete reviews; cross-tenant access is denied."""
    owner_headers = {"Authorization": f"Bearer {reviews_test_context['owner']}"}
    manager_headers = {"Authorization": f"Bearer {reviews_test_context['manager']}"}

    # Owner & manager can list and filter
    listed = client.get("/reviews?skipped=false&rating=5", headers=owner_headers)
    assert listed.status_code == 200
    assert len(listed.json()) >= 1
    review_id = listed.json()[0]["id"]

    assert client.get(f"/reviews/{review_id}", headers=manager_headers).status_code == 200

    # Denied staff roles
    for denied in ("waiter", "chef", "cashier"):
        h = {"Authorization": f"Bearer {reviews_test_context[denied]}"}
        assert client.get("/reviews", headers=h).status_code == 403
        assert client.get("/reviews/summary", headers=h).status_code == 403
        assert client.delete(f"/reviews/{review_id}", headers=h).status_code == 403

    # Customer cannot access admin review endpoints
    cust_headers = {"Authorization": f"Bearer {reviews_test_context['customer']}"}
    assert client.get("/reviews", headers=cust_headers).status_code == 401
    assert client.delete(f"/reviews/{review_id}", headers=cust_headers).status_code == 401

    # Cross-restaurant isolation
    r2_headers = {"Authorization": f"Bearer {reviews_test_context['rest2_manager']}"}
    assert client.get("/reviews?restaurant_id=1", headers=r2_headers).status_code == 403
    assert client.get(f"/reviews/{review_id}", headers=r2_headers).status_code == 404
    assert client.delete(f"/reviews/{review_id}", headers=r2_headers).status_code == 404

    # Owner can delete review
    del_resp = client.delete(f"/reviews/{review_id}", headers=owner_headers)
    assert del_resp.status_code == 200
    assert client.get(f"/reviews/{review_id}", headers=owner_headers).status_code == 404
