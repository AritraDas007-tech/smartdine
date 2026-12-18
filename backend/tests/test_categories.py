import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


@pytest.fixture(scope="module")
def auth_tokens():
    # Login as owner
    owner_resp = client.post("/auth/login", json={"email": "owner@spicegarden.com", "password": "Password123!"})
    owner_token = owner_resp.json()["access_token"]

    # Login as waiter
    waiter_resp = client.post("/auth/login", json={"email": "waiter@spicegarden.com", "password": "Password123!"})
    waiter_token = waiter_resp.json()["access_token"]

    # Login as manager of restaurant 2
    r2_resp = client.post("/auth/login", json={"email": "manager@resttwo.com", "password": "Password123!"})
    r2_token = r2_resp.json()["access_token"]

    return {
        "owner": owner_token,
        "waiter": waiter_token,
        "rest2_manager": r2_token,
    }


def test_category_crud_and_soft_delete(auth_tokens):
    headers = {"Authorization": f"Bearer {auth_tokens['owner']}"}

    # 1. Create Category
    create_resp = client.post("/admin/categories", headers=headers, json={
        "name": "Chef Specials",
        "description": "Exclusive seasonal dishes",
        "display_order": 10
    })
    assert create_resp.status_code == 201
    cat_id = create_resp.json()["id"]
    assert create_resp.json()["name"] == "Chef Specials"
    assert create_resp.json()["is_active"] is True

    # 2. Get Category
    get_resp = client.get(f"/admin/categories/{cat_id}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == cat_id

    # 3. Update Category
    update_resp = client.put(f"/admin/categories/{cat_id}", headers=headers, json={
        "description": "Updated seasonal dishes",
        "display_order": 12
    })
    assert update_resp.status_code == 200
    assert update_resp.json()["display_order"] == 12

    # 4. List Categories
    list_resp = client.get("/admin/categories", headers=headers)
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert any(c["id"] == cat_id for c in items)

    # 5. Soft Delete Category
    del_resp = client.delete(f"/admin/categories/{cat_id}", headers=headers)
    assert del_resp.status_code == 200

    # 6. Verify category is hidden from active list
    list_active_resp = client.get("/admin/categories", headers=headers)
    assert not any(c["id"] == cat_id for c in list_active_resp.json()["items"])


def test_category_role_permissions(auth_tokens):
    # Waiter can list categories
    waiter_headers = {"Authorization": f"Bearer {auth_tokens['waiter']}"}
    list_resp = client.get("/admin/categories", headers=waiter_headers)
    assert list_resp.status_code == 200

    # Waiter is DENIED creation
    create_resp = client.post("/admin/categories", headers=waiter_headers, json={
        "name": "Unauthorized Category",
        "display_order": 99
    })
    assert create_resp.status_code == 403


def test_category_cross_restaurant_isolation(auth_tokens):
    owner_headers = {"Authorization": f"Bearer {auth_tokens['owner']}"}
    r2_headers = {"Authorization": f"Bearer {auth_tokens['rest2_manager']}"}

    # Restaurant 1 creates a category
    create_resp = client.post("/admin/categories", headers=owner_headers, json={
        "name": "Rest 1 Secret Category",
        "display_order": 99
    })
    cat_id = create_resp.json()["id"]

    # Restaurant 2 manager cannot access Restaurant 1's category
    get_resp = client.get(f"/admin/categories/{cat_id}", headers=r2_headers)
    assert get_resp.status_code == 404
