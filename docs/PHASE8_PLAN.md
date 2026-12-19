# SmartDine AI — Phase 8 Implementation Plan & Architecture: Cashier, Billing & Dummy Payment

**Document Version:** 1.0  
**Status:** Implemented  
**Scope:** Phase 8 Cashier backend API (`/cashier/*`), Alembic migration for payment cashier/timestamp tracking, GST invoice generation, dummy Cash/Card/UPI payment flow, WebSocket `payment_completed` & `order_completed` broadcasts, responsive Cashier frontend (`frontend/cashier/`), and automated pytest tests.

---

## 1. Overview

Phase 8 completes the end-to-end dining lifecycle by implementing the **Cashier, Billing & Dummy Payment** module for `cashier`, `manager`, and `owner` roles. Cashiers can inspect served orders, calculate bills (subtotal, CGST/SGST tax split, optional discount, grand total), collect dummy payments via **Cash**, **Card**, or **UPI**, automatically generate a GST-compliant **Invoice** record, mark orders `COMPLETED`, and notify connected `admin`, `waiter`, and `customer` WebSocket clients in real time.

---

## 2. Objectives

1. **Cashier Billing API**: Provide tenant-isolated endpoints for dashboard metrics, order lookup, bill generation, dummy payment collection, payment history, and invoice listing.
2. **Strict Billing Rules**: Allow billing and payment strictly for `SERVED` orders; prevent duplicate payments on already paid/completed orders.
3. **Dummy Payment Support**: Support `CASH`, `CARD`, and `UPI` methods with `PENDING → PAID` status progression, storing `cashier_id` and `paid_at` timestamp.
4. **GST Invoice Generation**: Automatically create an `Invoice` record (`INV-YYYYMMDD-XXXXXX`) with subtotal, CGST/SGST breakdown, discount, and grand total upon payment.
5. **Real-Time WebSocket Events**: Broadcast `payment_completed` and `order_completed` to `admin`, `waiter`, and the customer's `table_session_id`.
6. **Responsive Cashier Frontend**: Build `frontend/cashier/` reusing `shared/api.js`, `shared/auth.js`, `shared/utils.js`, `shared/websocket.js`, and `shared/base.css`.

---

## 3. Folder / File Changes

```text
smartdine/
├── backend/
│   ├── migrations/versions/
│   │   └── d8a1f3c92b10_add_cashier_and_paid_at_to_payments.py
│   ├── app/
│   │   ├── main.py                              # Registered cashier_router
│   │   ├── models/
│   │   │   └── payment.py                       # Added PaymentStatus.PAID, cashier_id, paid_at
│   │   ├── schemas/
│   │   │   └── cashier.py                       # Cashier dashboard, bill, payment & invoice schemas
│   │   ├── api/
│   │   │   └── cashier.py                       # /cashier/* endpoints
│   │   └── services/
│   │       └── websocket_manager.py             # Added emit_payment_completed()
│   └── tests/
│       └── test_cashier.py                      # Cashier RBAC, tenancy, billing, payment & WS tests
├── frontend/
│   ├── admin/
│   │   ├── dashboard.html                       # Added Cashier card & nav link
│   │   └── login.js                             # Redirect cashier role to /cashier/index.html
│   └── cashier/
│       ├── index.html                           # Cashier dashboard, bill screen & invoice modal
│       ├── cashier.css                          # Responsive cashier layout
│       └── cashier.js                           # Billing actions, invoice modal & WebSocket updates
└── docs/
    └── PHASE8_PLAN.md                           # This Phase 8 documentation
```

---

## 4. Backend Architecture

- **Router (`app/api/cashier.py`)**: Uses `require_roles(UserRole.cashier, UserRole.manager, UserRole.owner)` and `get_db`. Eager-loads `order_items`, `restaurant`, `table_session.table`, `payments.cashier`, and `invoice` via `_cashier_order_query()`.
- **Bill Calculation (`_compute_bill_amounts`)**: Uses Python `Decimal` with `ROUND_HALF_UP` to compute `subtotal`, `tax_amount` split into `cgst_amount` + `sgst_amount`, `discount_amount`, and `grand_total`, rejecting discounts larger than `subtotal + tax_amount`.
- **Database Migration**: `d8a1f3c92b10_add_cashier_and_paid_at_to_payments.py` adds `cashier_id` (`FK users.id`) and `paid_at` (`DateTime(timezone=True)`) to `payments`.

---

## 5. Cashier Frontend (`frontend/cashier/`)

- **Summary Cards**: **Pending Bills**, **Paid Today**, **Revenue Today**, **Completed Orders**.
- **Orders & Bills List**: Filterable by `Pending Bill` (`SERVED`), `Completed` (`COMPLETED`), and `All`.
- **Bill & Payment Screen**: Displays Order #, Customer, Table, Status, itemized table (Item, Qty, Price, Total), editable Discount (`₹`), Subtotal, GST, Grand Total, and action buttons (**Generate Bill**, **Receive Cash**, **Receive Card**, **Receive UPI**, **Complete Order**).
- **Invoice Modal & List**: Displays Invoice Number, Restaurant, Table, Items, GST, Payment Method, Payment Status, Date, and Total.
- **Live Updates**: Subscribes to `WS /ws/admin` for `order_served`, `bill_requested`, `payment_completed`, and `order_completed`.

---

## 6. API Endpoints

| Method | Endpoint | Allowed Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/cashier/dashboard` | `cashier`, `manager`, `owner` | Returns `pending_bills`, `paid_today`, `revenue_today`, `completed_orders`. |
| `GET` | `/cashier/orders` | `cashier`, `manager`, `owner` | Lists `SERVED` and `COMPLETED` orders (optional `?status=`). |
| `GET` | `/cashier/orders/{id}` | `cashier`, `manager`, `owner` | Retrieves full order, payment, and invoice details. |
| `POST` | `/cashier/orders/{id}/generate-bill` | `cashier`, `manager`, `owner` | Computes bill & creates/updates `PENDING` payment for a `SERVED` order. |
| `POST` | `/cashier/orders/{id}/payment` | `cashier`, `manager`, `owner` | Collects Cash/Card/UPI payment (`PENDING → PAID`), creates `Invoice`, marks order `COMPLETED`, broadcasts WS events. |
| `GET` | `/cashier/payments` | `cashier`, `manager`, `owner` | Lists restaurant payment records newest first. |
| `GET` | `/cashier/invoices` | `cashier`, `manager`, `owner` | Lists generated GST invoices newest first. |

---

## 7. WebSocket Events

Upon `POST /cashier/orders/{id}/payment`, `ws_manager.emit_payment_completed(...)` broadcasts:
- `payment_completed` → `admin`, `waiter`, and customer `table_session_id`
- `order_completed` → `admin`, `waiter`, and customer `table_session_id`

---

## 8. RBAC & Security

- Allowed roles: `cashier`, `manager`, `owner`.
- `waiter`, `chef` → `403 Forbidden`.
- Customer session tokens & unauthenticated requests → `401 Unauthorized`.
- All queries and mutations filter by `restaurant_id == current_user.restaurant_id` (`404 Not Found` for cross-tenant IDs).
- All frontend text escaped with `escapeHtml()`.

---

## 9. Testing

Run full suite:
```powershell
d:\smartdine\.venv\Scripts\pytest.exe -v
```
`backend/tests/test_cashier.py` verifies:
- RBAC enforcement across all 5 staff roles, customer tokens, and unauthenticated requests
- Cross-restaurant tenant isolation
- Rejection of non-`SERVED` orders and unsupported payment methods
- Bill generation with CGST/SGST and discount calculation
- Dummy payment (`PENDING → PAID`), `cashier_id` & `paid_at` persistence, GST invoice generation, `COMPLETED` order status, duplicate payment rejection, and WebSocket `payment_completed` / `order_completed` delivery.
