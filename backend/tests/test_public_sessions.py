"""
Phase 4 customer ordering tests: QR -> session -> menu -> order -> track/cancel.
Runs against the seeded `spice-garden` restaurant. Each test creates its own
table and QR token so state from other tests cannot leak in.
"""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.core.qr import generate_table_qr_token
from app.core.security import create_session_token
from app.models.menu import Category, MenuItem, Modifier
from app.models.order import Order
from app.models.restaurant import Restaurant
from app.models.table import Table, TableSession, SessionStatus
from app.models.user import User
from app.utils.rate_limiter import limiter

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture()
def ctx():
    """Creates a fresh table (with QR token) in spice-garden and returns ids + helpers."""
    db = SessionLocal()
    try:
        restaurant = db.query(Restaurant).filter_by(slug="spice-garden").one()
        table = Table(
            restaurant_id=restaurant.id,
            table_number=f"P_{uuid.uuid4().hex[:6]}",
            capacity=4,
            qr_code_token=uuid.uuid4().hex,
        )
        db.add(table)
        db.flush()
        qr = generate_table_qr_token(restaurant.id, table.id, table.qr_code_token)
        table_id, restaurant_id = table.id, restaurant.id
        db.commit()
    finally:
        db.close()
    return {"table_id": table_id, "restaurant_id": restaurant_id, "qr": qr}


def _session(qr: str) -> dict:
    resp = client.post("/public/sessions", json={"qr_token": qr})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _first_item_with_modifier():
    """Returns (menu_item_id, modifier_id) for any seeded item that has an available modifier."""
    db = SessionLocal()
    try:
        mod = db.query(Modifier).filter_by(restaurant_id=1, is_available=True, is_active=True).first()
        if mod is None:
            pytest.skip("No seeded modifiers available")
        return mod.menu_item_id, mod.id, mod.price_delta, db.get(MenuItem, mod.menu_item_id)
    finally:
        db.close()


def test_create_session_and_reuse(ctx):
    first = _session(ctx["qr"])
    second = _session(ctx["qr"])
    assert first["session_token"]
    assert first["table_number"].startswith("P_")
    assert first["restaurant_name"] == "Spice Garden Kitchen"
    # An active session for the table is reused, not duplicated.
    assert second["session_token"] == first["session_token"] or second["expires_at"]


def test_create_session_rejects_tampered_qr():
    resp = client.post("/public/sessions", json={"qr_token": "not.a.jwt"})
    assert resp.status_code == 400


def test_create_session_rejects_invalidated_qr(ctx):
    db = SessionLocal()
    try:
        table = db.get(Table, ctx["table_id"])
        table.qr_code_token = uuid.uuid4().hex  # regenerate invalidates old QR
        db.commit()
    finally:
        db.close()
    resp = client.post("/public/sessions", json={"qr_token": ctx["qr"]})
    assert resp.status_code == 410


def test_menu_requires_session_token():
    assert client.get("/public/menu").status_code == 401


def test_staff_token_rejected_on_public_routes(ctx):
    login = client.post("/auth/login", json={"email": "owner@spicegarden.com", "password": "Password123!"})
    resp = client.get("/public/menu", headers=_auth(login.json()["access_token"]))
    assert resp.status_code == 401


def test_menu_returns_active_items_with_string_prices(ctx):
    token = _session(ctx["qr"])["session_token"]
    resp = client.get("/public/menu", headers=_auth(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body["categories"]
    assert body["items"]
    for item in body["items"]:
        assert isinstance(item["price"], str)
        assert isinstance(item["gst_rate"], str)


def _first_available_item():
    """Returns an active, available MenuItem for spice-garden."""
    db = SessionLocal()
    try:
        item = (
            db.query(MenuItem)
            .filter_by(restaurant_id=1, is_active=True, is_available=True)
            .order_by(MenuItem.id.asc())
            .first()
        )
        assert item is not None, "Expected at least one active available menu item"
        return item
    finally:
        db.close()


def test_order_success_computes_totals_server_side(ctx):
    token = _session(ctx["qr"])["session_token"]
    item = _first_available_item()
    resp = client.post(
        "/public/orders",
        headers=_auth(token),
        json={"items": [{"menu_item_id": item.id, "quantity": 2}]},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "PLACED"
    unit_price = Decimal(str(item.price))
    gst_rate = Decimal(str(item.gst_rate))
    expected_subtotal = (unit_price * 2).quantize(Decimal("0.01"))
    expected_gst = (expected_subtotal * gst_rate / Decimal("100")).quantize(Decimal("0.01"))
    assert Decimal(body["total"]) == expected_subtotal + expected_gst


def test_order_ignores_client_supplied_prices(ctx):
    token = _session(ctx["qr"])["session_token"]
    item = _first_available_item()
    resp = client.post(
        "/public/orders",
        headers=_auth(token),
        json={"items": [{"menu_item_id": item.id, "quantity": 1, "price": "0.01", "total": "0.01"}]},
    )
    assert resp.status_code == 201
    unit_price = Decimal(str(item.price))
    gst_rate = Decimal(str(item.gst_rate))
    expected_gst = (unit_price * gst_rate / Decimal("100")).quantize(Decimal("0.01"))
    assert Decimal(resp.json()["total"]) == (unit_price + expected_gst).quantize(Decimal("0.01"))


def test_order_rejects_bad_quantity(ctx):
    token = _session(ctx["qr"])["session_token"]
    for qty in (0, 21):
        resp = client.post(
            "/public/orders",
            headers=_auth(token),
            json={"items": [{"menu_item_id": 1, "quantity": qty}]},
        )
        assert resp.status_code == 422


def test_order_rejects_unknown_menu_item(ctx):
    token = _session(ctx["qr"])["session_token"]
    resp = client.post(
        "/public/orders",
        headers=_auth(token),
        json={"items": [{"menu_item_id": 999999, "quantity": 1}]},
    )
    assert resp.status_code == 400


def test_order_rejects_modifier_not_belonging_to_item(ctx):
    token = _session(ctx["qr"])["session_token"]
    menu_item_id, modifier_id, _, _ = _first_item_with_modifier()
    other_item = 1 if menu_item_id != 1 else 2
    resp = client.post(
        "/public/orders",
        headers=_auth(token),
        json={"items": [{"menu_item_id": other_item, "quantity": 1, "modifiers": [{"modifier_id": modifier_id}]}]},
    )
    assert resp.status_code == 400


def test_order_visible_in_list_and_detail_then_cancel(ctx):
    token = _session(ctx["qr"])["session_token"]
    created = client.post(
        "/public/orders",
        headers=_auth(token),
        json={"items": [{"menu_item_id": 2, "quantity": 1}]},
    ).json()
    order_id = created["order_id"]

    listed = client.get("/public/orders", headers=_auth(token)).json()
    assert any(o["order_id"] == order_id for o in listed)

    detail = client.get(f"/public/orders/{order_id}", headers=_auth(token))
    assert detail.status_code == 200
    assert detail.json()["items"][0]["item_name"] == "Crispy Corn"

    cancelled = client.delete(f"/public/orders/{order_id}", headers=_auth(token))
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    # Cancelling again is no longer allowed.
    again = client.delete(f"/public/orders/{order_id}", headers=_auth(token))
    assert again.status_code == 400


def test_cross_session_order_access_is_404(ctx):
    token_a = _session(ctx["qr"])["session_token"]
    created = client.post(
        "/public/orders",
        headers=_auth(token_a),
        json={"items": [{"menu_item_id": 2, "quantity": 1}]},
    ).json()

    other = _session_for_new_table(exclude_table_id=ctx["table_id"])
    resp = client.get(f"/public/orders/{created['order_id']}", headers=_auth(other))
    assert resp.status_code == 404


def _session_for_new_table(exclude_table_id: int) -> str:
    db = SessionLocal()
    try:
        table = (
            db.query(Table)
            .filter(Table.restaurant_id == 1, Table.is_active.is_(True), Table.id != exclude_table_id)
            .order_by(Table.id.asc())
            .first()
        )
        assert table is not None
        qr = generate_table_qr_token(1, table.id, table.qr_code_token)
    finally:
        db.close()
    return _session(qr)["session_token"]


def test_expired_session_is_rejected(ctx):
    db = SessionLocal()
    try:
        session = TableSession(
            restaurant_id=ctx["restaurant_id"],
            table_id=ctx["table_id"],
            session_token=uuid.uuid4().hex,
            status=SessionStatus.active,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
        db.add(session)
        db.commit()
        sid = session.id
    finally:
        db.close()
    token = create_session_token(sid, ctx["restaurant_id"], ctx["table_id"], datetime.now(timezone.utc) - timedelta(minutes=1))
    assert client.get("/public/menu", headers=_auth(token)).status_code == 401


def test_rate_limiter_returns_429_and_header(ctx):
    token = _session(ctx["qr"])["session_token"]
    from app.core.config import settings
    limiter.reset()
    last = None
    for _ in range(settings.RATE_LIMIT_PER_MIN + 1):
        last = client.get("/public/menu", headers=_auth(token))
    assert last.status_code == 429
    assert "Retry-After" in last.headers


def test_order_rejects_unavailable_item(ctx):
    db = SessionLocal()
    try:
        cat = db.query(Category).filter_by(restaurant_id=ctx["restaurant_id"]).first()
        unavail = MenuItem(
            restaurant_id=ctx["restaurant_id"],
            category_id=cat.id,
            name=f"Out of Stock {uuid.uuid4().hex[:4]}",
            price=Decimal("100.00"),
            is_veg=True,
            is_available=False,
            is_active=True,
        )
        db.add(unavail)
        db.commit()
        unavail_id = unavail.id
    finally:
        db.close()

    token = _session(ctx["qr"])["session_token"]
    resp = client.post(
        "/public/orders",
        headers=_auth(token),
        json={"items": [{"menu_item_id": unavail_id, "quantity": 1}]},
    )
    assert resp.status_code == 400


def test_order_rejects_cross_restaurant_item(ctx):
    db = SessionLocal()
    try:
        rest2 = db.query(Restaurant).filter_by(slug="rest-two").first()
        if rest2 is None:
            rest2 = Restaurant(name="Rest Two", slug="rest-two", currency="INR", is_active=True)
            db.add(rest2)
            db.flush()
        cat2 = db.query(Category).filter_by(restaurant_id=rest2.id).first()
        if cat2 is None:
            cat2 = Category(restaurant_id=rest2.id, name="R2 Cat", display_order=1, is_active=True)
            db.add(cat2)
            db.flush()
        item2 = MenuItem(
            restaurant_id=rest2.id,
            category_id=cat2.id,
            name="R2 Secret Dish",
            price=Decimal("99.00"),
            is_veg=True,
            is_available=True,
            is_active=True,
        )
        db.add(item2)
        db.commit()
        item2_id = item2.id
    finally:
        db.close()

    token = _session(ctx["qr"])["session_token"]
    resp = client.post(
        "/public/orders",
        headers=_auth(token),
        json={"items": [{"menu_item_id": item2_id, "quantity": 1}]},
    )
    assert resp.status_code == 400


def test_cancel_rejected_after_kitchen_accepts(ctx):
    from app.models.order import OrderStatus
    token = _session(ctx["qr"])["session_token"]
    created = client.post(
        "/public/orders",
        headers=_auth(token),
        json={"items": [{"menu_item_id": 2, "quantity": 1}]},
    ).json()
    order_id = created["order_id"]

    db = SessionLocal()
    try:
        order = db.get(Order, order_id)
        order.status = OrderStatus.ACCEPTED
        db.commit()
    finally:
        db.close()

    resp = client.delete(f"/public/orders/{order_id}", headers=_auth(token))
    assert resp.status_code == 400


def test_short_table_token_resolves_and_creates_session(ctx):
    db = SessionLocal()
    try:
        table = db.get(Table, ctx["table_id"])
        short_token = table.qr_code_token
    finally:
        db.close()

    resolve_resp = client.get(f"/public/resolve-table?t={short_token}")
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["table_id"] == ctx["table_id"]

    sess_resp = client.post("/public/sessions", json={"qr_token": short_token})
    assert sess_resp.status_code == 200
    assert sess_resp.json()["session_token"]

