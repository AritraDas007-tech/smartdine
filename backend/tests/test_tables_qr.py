import uuid
import jwt
import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


@pytest.fixture(scope="module")
def auth_tokens():
    owner_resp = client.post("/auth/login", json={"email": "owner@spicegarden.com", "password": "Password123!"})
    cashier_resp = client.post("/auth/login", json={"email": "cashier@spicegarden.com", "password": "Password123!"})

    return {
        "owner": owner_resp.json()["access_token"],
        "cashier": cashier_resp.json()["access_token"],
    }


def test_table_crud_and_qr_generation(auth_tokens):
    headers = {"Authorization": f"Bearer {auth_tokens['owner']}"}
    test_tbl_num = f"T_{uuid.uuid4().hex[:6]}"

    # 1. Create Table
    create_resp = client.post("/admin/tables", headers=headers, json={
        "table_number": test_tbl_num,
        "capacity": 6
    })
    assert create_resp.status_code == 201
    table_data = create_resp.json()
    table_id = table_data["id"]
    assert table_data["table_number"] == test_tbl_num
    assert "qr_token" in table_data
    assert "/customer/?t=" in table_data["qr_customer_url"]
    assert "localhost:8080" not in table_data["qr_customer_url"]

    # 2. Download QR Code PNG
    qr_resp = client.get(f"/admin/tables/{table_id}/qr", headers=headers)
    assert qr_resp.status_code == 200
    assert qr_resp.headers["content-type"] == "image/png"
    assert len(qr_resp.content) > 100  # valid image bytes

    # 3. Public Resolver Validates Token
    token = table_data["qr_token"]
    resolve_resp = client.get(f"/public/resolve-table?t={token}")
    assert resolve_resp.status_code == 200
    resolved = resolve_resp.json()
    assert resolved["is_valid"] is True
    assert resolved["table_number"] == test_tbl_num
    assert resolved["restaurant_name"] == "Spice Garden Kitchen"

    # 4. Regenerate QR Token
    regen_resp = client.post(f"/admin/tables/{table_id}/regenerate-qr", headers=headers)
    assert regen_resp.status_code == 200
    new_token = regen_resp.json()["qr_token"]
    assert new_token != token

    # 5. Old Token is now INVALID (410 Gone)
    old_resolve_resp = client.get(f"/public/resolve-table?t={token}")
    assert old_resolve_resp.status_code == 410

    # 6. New Token works
    new_resolve_resp = client.get(f"/public/resolve-table?t={new_token}")
    assert new_resolve_resp.status_code == 200


def test_public_resolver_tampered_token_rejected():
    # Malformed token
    bad_resp = client.get("/public/resolve-table?t=invalid.malformed.jwt")
    assert bad_resp.status_code == 400

    # Tampered signature
    tampered = (
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
        "eyJzdWIiOiJ0YWJsZV9xciIsInJlc3RhdXJhbnRfaWQiOjEsInRhYmxlX2lkIjoxfQ."
        "InvalidSignatureXYZ"
    )
    tampered_resp = client.get(f"/public/resolve-table?t={tampered}")
    assert tampered_resp.status_code == 400


def test_table_permissions(auth_tokens):
    cashier_headers = {"Authorization": f"Bearer {auth_tokens['cashier']}"}

    # Cashier can list tables
    list_resp = client.get("/admin/tables", headers=cashier_headers)
    assert list_resp.status_code == 200

    # Cashier CANNOT create table
    create_resp = client.post("/admin/tables", headers=cashier_headers, json={
        "table_number": "T_UNAUTH",
        "capacity": 2
    })
    assert create_resp.status_code == 403
