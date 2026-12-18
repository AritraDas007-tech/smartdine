from datetime import timedelta
import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.api.deps import require_roles, verify_restaurant_access
from app.models.restaurant import Restaurant
from app.models.user import User, UserRole

client = TestClient(app)

# Register test routes to verify require_roles and verify_restaurant_access dependencies
test_router = APIRouter(prefix="/test", tags=["Testing"])


@test_router.get("/manager-area")
def manager_only_endpoint(current_user: User = Depends(require_roles(UserRole.owner, UserRole.manager))):
    return {"message": f"Welcome {current_user.full_name}", "role": current_user.role}


@test_router.get("/restaurants/{restaurant_id}/orders")
def restaurant_orders_endpoint(
    restaurant_id: int,
    current_user: User = Depends(verify_restaurant_access)
):
    return {"message": "Access granted", "restaurant_id": restaurant_id}


app.include_router(test_router)
# Ensure catch-all static frontend mount remains last in router order
for _i, _r in enumerate(list(app.router.routes)):
    if getattr(_r, "name", None) == "frontend":
        app.router.routes.append(app.router.routes.pop(_i))
        break


@pytest.fixture(scope="module")
def setup_test_users():
    """Ensure test users and a second restaurant exist for cross-tenant testing."""
    db = SessionLocal()
    try:
        # Create second restaurant for cross-tenant testing
        rest2 = db.query(Restaurant).filter(Restaurant.slug == "rest-two").first()
        if not rest2:
            rest2 = Restaurant(
                name="Second Restaurant",
                slug="rest-two",
                currency="INR",
                is_active=True
            )
            db.add(rest2)
            db.flush()

        # Inactive user in restaurant 1
        inactive_user = db.query(User).filter(User.email == "inactive@spicegarden.com").first()
        if not inactive_user:
            inactive_user = User(
                restaurant_id=1,
                email="inactive@spicegarden.com",
                hashed_password=get_password_hash("Password123!"),
                full_name="Inactive Person",
                role=UserRole.waiter,
                is_active=False
            )
            db.add(inactive_user)

        # User in restaurant 2
        user_rest2 = db.query(User).filter(User.email == "manager@resttwo.com").first()
        if not user_rest2:
            user_rest2 = User(
                restaurant_id=rest2.id,
                email="manager@resttwo.com",
                hashed_password=get_password_hash("Password123!"),
                full_name="Manager Two",
                role=UserRole.manager,
                is_active=True
            )
            db.add(user_rest2)

        db.commit()
    finally:
        db.close()


def test_login_success(setup_test_users):
    """Test successful login with email and password returns valid tokens."""
    payload = {
        "email": "owner@spicegarden.com",
        "password": "Password123!"
    }
    response = client.post("/auth/login", json=payload)
    assert response.status_code == 200

    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"


def test_login_incorrect_password(setup_test_users):
    """Test login failure with incorrect password returns 401."""
    payload = {
        "email": "owner@spicegarden.com",
        "password": "WrongPassword!"
    }
    response = client.post("/auth/login", json=payload)
    assert response.status_code == 401
    assert "Incorrect email or password" in response.json()["detail"]


def test_login_nonexistent_user(setup_test_users):
    """Test login failure with non-existent email returns 401."""
    payload = {
        "email": "ghost@spicegarden.com",
        "password": "Password123!"
    }
    response = client.post("/auth/login", json=payload)
    assert response.status_code == 401
    assert "Incorrect email or password" in response.json()["detail"]


def test_login_inactive_user(setup_test_users):
    """Test login failure for inactive user returns 403."""
    payload = {
        "email": "inactive@spicegarden.com",
        "password": "Password123!"
    }
    response = client.post("/auth/login", json=payload)
    assert response.status_code == 403
    assert "Inactive user account" in response.json()["detail"]


def test_get_me_success(setup_test_users):
    """Test GET /auth/me returns user profile and NEVER returns hashed_password."""
    # First login to obtain token
    login_resp = client.post("/auth/login", json={
        "email": "manager@spicegarden.com",
        "password": "Password123!"
    })
    token = login_resp.json()["access_token"]

    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200

    user_data = response.json()
    assert user_data["email"] == "manager@spicegarden.com"
    assert user_data["role"] == "manager"
    assert user_data["restaurant_id"] == 1
    assert user_data["full_name"] == "Priya Patel"
    # Verify hashed_password is NOT exposed
    assert "hashed_password" not in user_data
    assert "password" not in user_data


def test_get_me_invalid_token(setup_test_users):
    """Test GET /auth/me with an invalid token returns 401."""
    response = client.get("/auth/me", headers={"Authorization": "Bearer invalid.fake.token"})
    assert response.status_code == 401


def test_get_me_expired_token(setup_test_users):
    """Test GET /auth/me with an expired token returns 401 with Token has expired."""
    expired_token = create_access_token(
        subject="1",
        claims={"email": "owner@spicegarden.com", "role": "owner", "restaurant_id": 1},
        expires_delta=timedelta(seconds=-10)
    )
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert response.status_code == 401
    assert "Token has expired" in response.json()["detail"]


def test_refresh_token_flow(setup_test_users):
    """Test POST /auth/refresh with valid refresh token returns new access and refresh tokens."""
    login_resp = client.post("/auth/login", json={
        "email": "chef@spicegarden.com",
        "password": "Password123!"
    })
    refresh_token = login_resp.json()["refresh_token"]

    response = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 200

    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data

    # Verify new access token works on /auth/me
    me_resp = client.get("/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "chef@spicegarden.com"


def test_refresh_token_rejects_access_token(setup_test_users):
    """Test POST /auth/refresh rejects an access token passed as refresh token."""
    login_resp = client.post("/auth/login", json={
        "email": "waiter@spicegarden.com",
        "password": "Password123!"
    })
    access_token = login_resp.json()["access_token"]

    response = client.post("/auth/refresh", json={"refresh_token": access_token})
    assert response.status_code == 401
    assert "Invalid token type for refresh" in response.json()["detail"]


def test_role_based_access_control(setup_test_users):
    """Test that require_roles allows permitted roles and denies unauthorized roles."""
    # 1. Login as waiter (unauthorized for manager-only endpoint)
    waiter_login = client.post("/auth/login", json={
        "email": "waiter@spicegarden.com",
        "password": "Password123!"
    })
    waiter_token = waiter_login.json()["access_token"]

    waiter_resp = client.get("/test/manager-area", headers={"Authorization": f"Bearer {waiter_token}"})
    assert waiter_resp.status_code == 403
    assert "Operation not permitted" in waiter_resp.json()["detail"]

    # 2. Login as manager (permitted)
    manager_login = client.post("/auth/login", json={
        "email": "manager@spicegarden.com",
        "password": "Password123!"
    })
    manager_token = manager_login.json()["access_token"]

    manager_resp = client.get("/test/manager-area", headers={"Authorization": f"Bearer {manager_token}"})
    assert manager_resp.status_code == 200
    assert manager_resp.json()["role"] == "manager"


def test_cross_restaurant_access_denied(setup_test_users):
    """Test that verify_restaurant_access prevents cross-tenant access."""
    # User belongs to Restaurant 1
    login_resp = client.post("/auth/login", json={
        "email": "manager@spicegarden.com",
        "password": "Password123!"
    })
    r1_token = login_resp.json()["access_token"]

    # Accessing Restaurant 1 orders -> OK
    ok_resp = client.get("/test/restaurants/1/orders", headers={"Authorization": f"Bearer {r1_token}"})
    assert ok_resp.status_code == 200

    # Accessing Restaurant 2 orders -> 403 Forbidden
    denied_resp = client.get("/test/restaurants/2/orders", headers={"Authorization": f"Bearer {r1_token}"})
    assert denied_resp.status_code == 403
    assert "Access to another restaurant's data is forbidden" in denied_resp.json()["detail"]
