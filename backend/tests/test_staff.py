import uuid
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.models.restaurant import Restaurant
from app.models.staff import Attendance, Shift, ShiftAssignment
from app.models.user import User, UserRole

client = TestClient(app)


@pytest.fixture(scope="module")
def staff_test_context():
    """Provides tokens across roles/restaurants and cleans up created staff/attendance/shifts."""
    db = SessionLocal()
    created_user_ids = []
    created_shift_ids = []
    try:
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
            db.commit()

        def _login(email: str) -> str:
            resp = client.post("/auth/login", json={"email": email, "password": "Password123!"})
            assert resp.status_code == 200
            return resp.json()["access_token"]

        yield {
            "owner": _login("owner@spicegarden.com"),
            "manager": _login("manager@spicegarden.com"),
            "waiter": _login("waiter@spicegarden.com"),
            "chef": _login("chef@spicegarden.com"),
            "cashier": _login("cashier@spicegarden.com"),
            "rest2_manager": _login("manager@resttwo.com"),
            "created_user_ids": created_user_ids,
            "created_shift_ids": created_shift_ids,
        }
    finally:
        if created_shift_ids:
            db.query(ShiftAssignment).filter(ShiftAssignment.shift_id.in_(created_shift_ids)).delete(synchronize_session=False)
            db.query(Shift).filter(Shift.id.in_(created_shift_ids)).delete(synchronize_session=False)
        if created_user_ids:
            db.query(Attendance).filter(Attendance.user_id.in_(created_user_ids)).delete(synchronize_session=False)
            db.query(User).filter(User.id.in_(created_user_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_staff_rbac_enforcement(staff_test_context):
    """Only owner and manager may access /staff, /attendance, and /shifts endpoints."""
    for allowed in ("owner", "manager"):
        h = {"Authorization": f"Bearer {staff_test_context[allowed]}"}
        assert client.get("/staff", headers=h).status_code == 200
        assert client.get("/attendance", headers=h).status_code == 200
        assert client.get("/shifts", headers=h).status_code == 200

    for denied in ("waiter", "chef", "cashier"):
        h = {"Authorization": f"Bearer {staff_test_context[denied]}"}
        assert client.get("/staff", headers=h).status_code == 403
        assert client.post("/attendance/check-in", headers=h).status_code == 403
        assert client.get("/shifts", headers=h).status_code == 403

    assert client.get("/staff").status_code == 401


def test_staff_crud_and_last_login(staff_test_context):
    """Tests employee creation (including 'kitchen' alias), read, update, login last_login update, and soft-delete."""
    headers = {"Authorization": f"Bearer {staff_test_context['owner']}"}
    email = f"staff_{uuid.uuid4().hex[:6]}@spicegarden.com"
    phone = f"98{str(uuid.uuid4().int)[:8]}"

    # Create
    create_resp = client.post(
        "/staff",
        headers=headers,
        json={
            "full_name": "Karan Gill",
            "email": email,
            "phone": phone,
            "role": "kitchen",
            "password": "Password123!",
            "employee_code": "EMP-TEST-1",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    emp = create_resp.json()
    emp_id = emp["id"]
    staff_test_context["created_user_ids"].append(emp_id)
    assert emp["role"] == "chef"
    assert emp["employee_id"] == "EMP-TEST-1"
    assert emp["last_login"] is None

    # Login updates last_login
    login_resp = client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert login_resp.status_code == 200

    get_resp = client.get(f"/staff/{emp_id}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["last_login"] is not None

    # Update
    upd_resp = client.put(
        f"/staff/{emp_id}",
        headers=headers,
        json={"full_name": "Karan Gill Jr", "role": "waiter"},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["full_name"] == "Karan Gill Jr"
    assert upd_resp.json()["role"] == "waiter"

    # Soft delete
    del_resp = client.delete(f"/staff/{emp_id}", headers=headers)
    assert del_resp.status_code == 200
    assert client.get(f"/staff/{emp_id}", headers=headers).json()["is_active"] is False


def test_attendance_check_in_and_check_out(staff_test_context):
    """Tests check-in, duplicate check-in rejection, check-out, and working hours calculation."""
    headers = {"Authorization": f"Bearer {staff_test_context['manager']}"}
    emp_id = staff_test_context["created_user_ids"][0]

    ci_resp = client.post("/attendance/check-in", headers=headers, json={"user_id": emp_id})
    assert ci_resp.status_code == 201, ci_resp.text
    assert ci_resp.json()["check_out"] is None

    # Duplicate check-in rejected
    assert client.post("/attendance/check-in", headers=headers, json={"user_id": emp_id}).status_code == 400

    co_resp = client.post("/attendance/check-out", headers=headers, json={"user_id": emp_id})
    assert co_resp.status_code == 200, co_resp.text
    assert co_resp.json()["check_out"] is not None
    assert Decimal(str(co_resp.json()["working_hours"])) >= Decimal("0.00")

    list_resp = client.get(f"/attendance?user_id={emp_id}", headers=headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) >= 1


def test_shift_crud_and_assignment(staff_test_context):
    """Tests creating, updating, assigning employees to, and deleting a shift."""
    headers = {"Authorization": f"Bearer {staff_test_context['owner']}"}
    emp_id = staff_test_context["created_user_ids"][0]

    create_resp = client.post(
        "/shifts",
        headers=headers,
        json={
            "name": "Evening Shift",
            "start_time": "16:00:00",
            "end_time": "23:30:00",
            "assigned_employee_ids": [emp_id],
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    shift = create_resp.json()
    shift_id = shift["id"]
    staff_test_context["created_shift_ids"].append(shift_id)
    assert shift["name"] == "Evening Shift"
    assert len(shift["assigned_employees"]) == 1
    assert shift["assigned_employees"][0]["id"] == emp_id

    upd_resp = client.put(
        f"/shifts/{shift_id}",
        headers=headers,
        json={"name": "Night Shift", "assigned_employee_ids": []},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["name"] == "Night Shift"
    assert upd_resp.json()["assigned_employees"] == []

    del_resp = client.delete(f"/shifts/{shift_id}", headers=headers)
    assert del_resp.status_code == 200


def test_staff_tenant_isolation(staff_test_context):
    """Restaurant 2 manager cannot access or mutate restaurant 1 employees, attendance, or shifts."""
    r2_headers = {"Authorization": f"Bearer {staff_test_context['rest2_manager']}"}
    emp_id = staff_test_context["created_user_ids"][0]

    assert all(u["id"] != emp_id for u in client.get("/staff", headers=r2_headers).json())
    assert client.get(f"/staff/{emp_id}", headers=r2_headers).status_code == 404
    assert client.put(f"/staff/{emp_id}", headers=r2_headers, json={"full_name": "Hack"}).status_code == 404
    assert client.post("/attendance/check-in", headers=r2_headers, json={"user_id": emp_id}).status_code == 404
    assert client.post(
        "/shifts",
        headers=r2_headers,
        json={"name": "Cross Shift", "start_time": "09:00", "end_time": "17:00", "assigned_employee_ids": [emp_id]},
    ).status_code == 400


def test_staff_validation_rules(staff_test_context):
    """Tests backend Pydantic and uniqueness validation for staff creation."""
    headers = {"Authorization": f"Bearer {staff_test_context['owner']}"}
    valid_email = f"val_{uuid.uuid4().hex[:6]}@spicegarden.com"
    valid_phone = f"97{str(uuid.uuid4().int)[:8]}"

    # 1. Invalid name (numbers, special chars, too short)
    for bad_name in ("Jo", "John123", "Jane@Doe", "   "):
        resp = client.post(
            "/staff",
            headers=headers,
            json={
                "full_name": bad_name,
                "email": valid_email,
                "phone": valid_phone,
                "role": "waiter",
                "password": "Password123!",
            },
        )
        assert resp.status_code == 422

    # 2. Invalid email
    assert client.post(
        "/staff",
        headers=headers,
        json={
            "full_name": "Valid Name",
            "email": "not-an-email",
            "phone": valid_phone,
            "role": "waiter",
            "password": "Password123!",
        },
    ).status_code == 422

    # 3. Invalid phone (not 10 digits / non-numeric)
    for bad_phone in ("12345", "12345678901", "98765abcde", ""):
        assert client.post(
            "/staff",
            headers=headers,
            json={
                "full_name": "Valid Name",
                "email": valid_email,
                "phone": bad_phone,
                "role": "waiter",
                "password": "Password123!",
            },
        ).status_code == 422

    # 4. Empty required fields
    assert client.post("/staff", headers=headers, json={}).status_code == 422

    # 5. Invalid role
    assert client.post(
        "/staff",
        headers=headers,
        json={
            "full_name": "Valid Name",
            "email": valid_email,
            "phone": valid_phone,
            "role": "superadmin",
            "password": "Password123!",
        },
    ).status_code == 422

    # 6. Non-existent shift_id rejected (400)
    assert client.post(
        "/staff",
        headers=headers,
        json={
            "full_name": "Valid Name",
            "email": valid_email,
            "phone": valid_phone,
            "role": "waiter",
            "password": "Password123!",
            "shift_id": 999999,
        },
    ).status_code == 400

    # 7. Successful creation
    ok_resp = client.post(
        "/staff",
        headers=headers,
        json={
            "full_name": "  Aarav   Sharma  ",
            "email": f"  {valid_email}  ",
            "phone": valid_phone,
            "role": "cashier",
            "password": "Password123!",
            "is_active": True,
        },
    )
    assert ok_resp.status_code == 201, ok_resp.text
    created = ok_resp.json()
    staff_test_context["created_user_ids"].append(created["id"])
    assert created["full_name"] == "Aarav Sharma"

    # 8. Duplicate email within same restaurant (400)
    dup_email_resp = client.post(
        "/staff",
        headers=headers,
        json={
            "full_name": "Another Person",
            "email": valid_email,
            "phone": f"96{str(uuid.uuid4().int)[:8]}",
            "role": "waiter",
            "password": "Password123!",
        },
    )
    assert dup_email_resp.status_code == 400
    assert "Email" in dup_email_resp.json()["detail"]

    # 9. Duplicate phone within same restaurant (400)
    dup_phone_resp = client.post(
        "/staff",
        headers=headers,
        json={
            "full_name": "Another Person",
            "email": f"other_{uuid.uuid4().hex[:6]}@spicegarden.com",
            "phone": valid_phone,
            "role": "waiter",
            "password": "Password123!",
        },
    )
    assert dup_phone_resp.status_code == 400
    assert "Phone" in dup_phone_resp.json()["detail"]

