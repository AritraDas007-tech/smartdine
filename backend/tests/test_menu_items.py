import io
from decimal import Decimal
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


@pytest.fixture(scope="module")
def auth_tokens():
    owner_resp = client.post("/auth/login", json={"email": "owner@spicegarden.com", "password": "Password123!"})
    chef_resp = client.post("/auth/login", json={"email": "chef@spicegarden.com", "password": "Password123!"})
    waiter_resp = client.post("/auth/login", json={"email": "waiter@spicegarden.com", "password": "Password123!"})

    return {
        "owner": owner_resp.json()["access_token"],
        "chef": chef_resp.json()["access_token"],
        "waiter": waiter_resp.json()["access_token"],
    }


def create_dummy_image(ext="PNG", size=(100, 100), color="blue") -> io.BytesIO:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format=ext)
    buf.seek(0)
    return buf


def test_menu_item_crud_and_modifiers(auth_tokens):
    headers = {"Authorization": f"Bearer {auth_tokens['owner']}"}

    # 1. Create Menu Item
    item_payload = {
        "category_id": 1,
        "name": "Tandoori Soya Chaap",
        "description": "Marinated soya skewers",
        "price": "220.00",
        "is_veg": True,
        "is_available": True,
        "preparation_time_minutes": 15,
        "gst_rate": "5.00"
    }
    create_resp = client.post("/admin/menu-items", headers=headers, json=item_payload)
    assert create_resp.status_code == 201
    item_id = create_resp.json()["id"]
    assert Decimal(str(create_resp.json()["price"])) == Decimal("220.00")
    assert Decimal(str(create_resp.json()["gst_rate"])) == Decimal("5.00")

    # 2. Add Modifier
    mod_payload = {
        "group_name": "Dip Options",
        "name": "Mint Chutney",
        "price_delta": "30.00",
        "is_available": True
    }
    mod_resp = client.post(f"/admin/menu-items/{item_id}/modifiers", headers=headers, json=mod_payload)
    assert mod_resp.status_code == 201
    mod_id = mod_resp.json()["id"]
    assert Decimal(str(mod_resp.json()["price_delta"])) == Decimal("30.00")

    # 3. List Modifiers
    list_mods = client.get(f"/admin/menu-items/{item_id}/modifiers", headers=headers)
    assert list_mods.status_code == 200
    assert len(list_mods.json()) >= 1

    # 4. Soft Delete Menu Item
    del_resp = client.delete(f"/admin/menu-items/{item_id}", headers=headers)
    assert del_resp.status_code == 200


def test_availability_toggle_by_chef(auth_tokens):
    chef_headers = {"Authorization": f"Bearer {auth_tokens['chef']}"}
    owner_headers = {"Authorization": f"Bearer {auth_tokens['owner']}"}

    # Create item
    item_resp = client.post("/admin/menu-items", headers=owner_headers, json={
        "category_id": 1,
        "name": "Crispy Spring Rolls",
        "price": "160.00",
        "is_veg": True,
        "is_available": True
    })
    item_id = item_resp.json()["id"]

    # Chef toggles availability to False (Out of Stock)
    toggle_resp = client.patch(f"/admin/menu-items/{item_id}/availability", headers=chef_headers, json={
        "is_available": False
    })
    assert toggle_resp.status_code == 200
    assert toggle_resp.json()["is_available"] is False

    # Chef CANNOT delete item
    del_resp = client.delete(f"/admin/menu-items/{item_id}", headers=chef_headers)
    assert del_resp.status_code == 403


def test_image_upload_validation(auth_tokens):
    headers = {"Authorization": f"Bearer {auth_tokens['owner']}"}

    # Create item to receive image
    item_resp = client.post("/admin/menu-items", headers=headers, json={
        "category_id": 1,
        "name": "Test Image Dish",
        "price": "199.00",
        "is_veg": True
    })
    item_id = item_resp.json()["id"]

    # 1. Valid PNG upload
    png_buf = create_dummy_image("PNG")
    files = {"file": ("dish.png", png_buf, "image/png")}
    upload_resp = client.post(f"/admin/menu-items/{item_id}/image", headers=headers, files=files)
    assert upload_resp.status_code == 200
    assert "/uploads/" in upload_resp.json()["image_url"]

    # 2. Invalid Extension / Type rejected
    txt_buf = io.BytesIO(b"Hello world text file")
    files_txt = {"file": ("malicious.txt", txt_buf, "text/plain")}
    bad_type_resp = client.post(f"/admin/menu-items/{item_id}/image", headers=headers, files=files_txt)
    assert bad_type_resp.status_code == 400

    # 3. Oversized file (>2MB) rejected
    big_buf = io.BytesIO(b"x" * (2 * 1024 * 1024 + 100))
    files_big = {"file": ("huge.jpg", big_buf, "image/jpeg")}
    oversized_resp = client.post(f"/admin/menu-items/{item_id}/image", headers=headers, files=files_big)
    assert oversized_resp.status_code == 413
