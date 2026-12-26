# SmartDine AI — Phase 12 Implementation Plan & Architecture: Staff Management

**Document Version:** 1.0  
**Status:** Implemented  
**Scope:** Phase 12 Employee CRUD (`/staff`), Staff Attendance (`/attendance`), Shift Management (`/shifts`), `last_login` tracking in `/auth/login`, responsive Staff Management Dashboard (`frontend/admin/staff/`), and automated pytest tests.

---

## 1. Overview

Phase 12 delivers **Staff, Attendance, and Shift Management** for restaurant `owner` and `manager` roles. It extends the existing multi-tenant `User` model with `employee_code`, `join_date`, and `last_login`, adds `Attendance`, `Shift`, and `ShiftAssignment` tables via Alembic, and provides a tabbed Admin Staff Portal under `frontend/admin/staff/`.

---

## 2. Objectives

1. **Employee Lifecycle (`/staff`)**: List, create, view, update, and soft-deactivate restaurant staff across `owner`, `manager`, `cashier`, `kitchen` (`chef`), and `waiter` roles.
2. **Last Login Tracking**: Record `last_login` timestamp automatically on successful `/auth/login`.
3. **Attendance Tracking (`/attendance`)**: Support employee `check-in`, `check-out`, duplicate check-in prevention, and automatic `working_hours` calculation.
4. **Shift Scheduling (`/shifts`)**: Create, update, soft-delete work shifts and manage assigned employees via `shift_assignments`.
5. **Security & Tenant Isolation**: Restrict all endpoints strictly to `owner` and `manager` roles scoped by `restaurant_id`.

---

## 3. Folder / File Changes

```text
smartdine/
├── backend/
│   ├── migrations/versions/
│   │   └── f4c8e2a91b03_add_staff_attendance_and_shifts.py
│   ├── app/
│   │   ├── main.py                              # Registered staff_router, attendance_router, shifts_router
│   │   ├── models/
│   │   │   ├── __init__.py                      # Exported Attendance, Shift, ShiftAssignment
│   │   │   ├── user.py                          # Added employee_code, join_date, last_login
│   │   │   └── staff.py                         # Attendance, Shift, ShiftAssignment models
│   │   ├── schemas/
│   │   │   └── staff.py                         # Staff, Attendance & Shift Pydantic schemas
│   │   └── api/
│   │       ├── auth.py                          # Updated login() to persist last_login
│   │       └── staff.py                         # /staff, /attendance, /shifts routers
│   └── tests/
│       └── test_staff.py                        # RBAC, CRUD, attendance, shifts & tenancy tests
├── frontend/
│   └── admin/
│       ├── dashboard.html                       # Added Staff nav link & card
│       └── staff/
│           ├── index.html                       # Staff dashboard, tabs & modals
│           ├── staff.css                        # Responsive cards, tables & shift grid styles
│           └── staff.js                         # Employee CRUD, check-in/out & shift assignment UI
└── docs/
    └── PHASE12_PLAN.md                          # This Phase 12 documentation
```

---

## 4. API Endpoints

All endpoints require `owner` or `manager` JWT (`require_roles(UserRole.owner, UserRole.manager)`).

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/staff` | List employees (`include_inactive`, `role` filter). |
| `POST` | `/staff` | Create employee (`kitchen` accepted as alias for `chef`). |
| `GET` | `/staff/{id}` | Get employee details. |
| `PUT` | `/staff/{id}` | Update employee details, role, status, or password. |
| `DELETE` | `/staff/{id}` | Soft-deactivate employee (`is_active = False`). |
| `POST` | `/attendance/check-in` | Record check-in timestamp (rejects duplicate active check-in). |
| `POST` | `/attendance/check-out` | Record check-out and compute `working_hours`. |
| `GET` | `/attendance` | List attendance logs (`user_id`, `start_date`, `end_date`). |
| `GET` | `/shifts` | List active shifts and assigned employees. |
| `POST` | `/shifts` | Create shift with assigned employees. |
| `PUT` | `/shifts/{id}` | Update shift schedule or assigned employees. |
| `DELETE` | `/shifts/{id}` | Soft-delete shift (`is_active = False`). |

---

## 5. Testing

Run staff tests:
```powershell
d:\smartdine\.venv\Scripts\pytest.exe backend/tests/test_staff.py -v
```
Covered scenarios:
- RBAC enforcement (`owner`, `manager` allowed; `waiter`, `chef`, `cashier` `403`; unauthenticated `401`)
- Staff CRUD, `kitchen` role alias, `last_login` persistence, and soft-deactivation
- Attendance check-in, duplicate prevention (`400`), check-out, and `working_hours` calculation
- Shift creation, employee assignment, update, and deletion
- Cross-restaurant tenant isolation (`404` / `400`)
