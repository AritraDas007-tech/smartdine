# SmartDine AI — Phase 7 Implementation Plan & Architecture: Waiter Module

**Document Version:** 1.0  
**Status:** Implemented  
**Scope:** Phase 7 Waiter backend API (`/waiter/*`), real-time WebSocket integration (`order_ready`, `order_served`, `bill_requested`), mobile-first Waiter Portal frontend (`frontend/waiter/`), and automated pytest tests.

---

## 1. Overview

Phase 7 implements the **Waiter Module** for floor service staff (`waiter`, `manager`, and `owner` roles). Waiters receive real-time `order_ready` notifications from the Kitchen Display System, serve completed dishes (`READY → SERVED`), manage dining table occupancy statuses, and trigger bill requests (`bill_requested`) for the cashier/admin dashboard.

---

## 2. Objectives

1. **Waiter Service API**: Provide endpoints for listing/inspecting `READY` and `SERVED` orders, marking orders as `SERVED`, viewing/updating table statuses, and requesting customer bills.
2. **Strict Lifecycle Enforcement**: Reuse `validate_order_transition()` so only `READY` orders can transition to `SERVED` (`COMPLETED` remains reserved for Cashier in Phase 8).
3. **Real-Time WebSocket Integration**: Receive `order_ready` events automatically and broadcast `order_served` and `bill_requested` to waiter, admin, and customer WebSocket clients without frontend polling.
4. **Mobile-First Waiter Dashboard**: Build `frontend/waiter/` with summary metric cards, order cards, table cards, filtering, search, and live WebSocket synchronization.
5. **Comprehensive Automated Tests**: Verify RBAC, tenant isolation, valid/invalid transitions, WebSocket broadcasts, table updates, and bill requests with `pytest`.

---

## 3. Folder / File Changes

```text
smartdine/
├── backend/
│   ├── app/
│   │   ├── main.py                              # Registered waiter_router
│   │   ├── api/
│   │   │   └── waiter.py                        # Waiter API router (/waiter/*)
│   │   ├── schemas/
│   │   │   └── waiter.py                        # WaiterOrderRead, WaiterTableRead, BillRequestResponse
│   │   └── services/
│   │       └── websocket_manager.py             # Extended READY->SERVED broadcast to admin + waiter
│   └── tests/
│       └── test_waiter.py                       # Waiter RBAC, tenancy, transitions, WS & bill tests
├── frontend/
│   └── waiter/
│       ├── index.html                           # Waiter Portal layout (cards, orders, tables)
│       ├── waiter.css                           # Mobile-first responsive Waiter styles
│       └── waiter.js                            # WebSocket-driven UI, filters, search & actions
└── docs/
    └── PHASE7_PLAN.md                           # This Phase 7 documentation
```

---

## 4. Backend Architecture

- **Router (`app/api/waiter.py`)**: Uses `require_roles(UserRole.waiter, UserRole.manager, UserRole.owner)` and `get_db` from `app.api.deps`. Logs state-mutating operations (`SERVED`, table status updates, bill requests) via Python `logging`.
- **Schemas (`app/schemas/waiter.py`)**: Defines `WaiterOrderItemRead`, `WaiterOrderRead`, `WaiterTableStatusUpdate`, `WaiterTableRead`, and `BillRequestResponse` using Pydantic v2 and `Decimal` money types.
- **State Validation (`app/services/order_transitions.py`)**: Enforces `READY → SERVED`.
- **Query Optimization**: `_waiter_order_query()` uses `joinedload(Order.order_items)` and `joinedload(Order.table_session).joinedload(TableSession.table)`. `GET /waiter/tables` fetches active sessions in a single batch query and maps them by `table_id`.

---

## 5. Waiter Dashboard (Frontend)

Located at `frontend/waiter/` (`index.html`, `waiter.css`, `waiter.js`) with zero inline CSS/JS and XSS-safe rendering via `escapeHtml()`:

- **Dashboard Summary Cards**:
  - **Ready Orders** (`READY` count)
  - **Occupied Tables** (tables with `status === 'occupied'` or an active `TableSession`)
  - **Pending Bills** (`SERVED` orders awaiting checkout)
  - **Orders Served Today** (`SERVED` orders updated/created today)
- **Service Orders Section**:
  - Displays Order Number, Table Number, Timestamp, Customer Name, Line Items, Status Badge, Total, **Mark Served** button (`READY`), and **Request Bill** button (`SERVED`).
  - Filters: Status chips (`Ready`, `Served`, `All`) and Table Number dropdown.
  - Search: Live filter by Order Number or Table Number.
- **Dining Tables Section**:
  - Displays Table Number, Capacity, Current Status badge, Active Session status, and an inline status selector (`available`, `occupied`, `reserved`, `inactive`).
- **Real-Time Auto-Refresh**: Connects to `WS /ws/waiter` via `createWebSocketClient()` from `shared/websocket.js` (no polling).

---

## 6. API Endpoints

| Method | Endpoint | Allowed Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/waiter/orders` | `waiter`, `manager`, `owner` | List `READY`/`SERVED` orders (`?status=`, `?table_number=`, `?search=`). |
| `GET` | `/waiter/orders/{id}` | `waiter`, `manager`, `owner` | Get single order details. |
| `PATCH` | `/waiter/orders/{id}/served` | `waiter`, `manager`, `owner` | Transition `READY → SERVED` and broadcast WebSocket events. |
| `GET` | `/waiter/tables` | `waiter`, `manager`, `owner` | List active tables with current status and active session info. |
| `PATCH` | `/waiter/tables/{id}/status` | `waiter`, `manager`, `owner` | Update table status (`available`, `occupied`, `reserved`, `inactive`). |
| `POST` | `/waiter/request-bill/{order_id}` | `waiter`, `manager`, `owner` | Request bill for a `SERVED` order and notify `admin` & `waiter`. |

---

## 7. WebSocket Events

- **Incoming (Waiter Portal listens on `/ws/waiter`)**:
  - `order_ready`: Triggered by Kitchen when an order becomes `READY`; displays a toast and refreshes the order list.
  - `order_served`: Syncs across connected waiter tabs when an order is served.
  - `bill_requested`: Syncs bill request notifications.
- **Outgoing (Waiter API broadcasts)**:
  - `PATCH /waiter/orders/{id}/served`: Emits `order_served` to `waiter` and `admin`, and `order_status_changed` to the customer `table_session_id`.
  - `POST /waiter/request-bill/{order_id}`: Emits `bill_requested` to `admin` and `waiter`.

---

## 8. RBAC

| Role | Access to `/waiter/*` |
| :--- | :--- |
| `waiter` | Allowed (`200`) |
| `manager` | Allowed (`200`) |
| `owner` | Allowed (`200`) |
| `chef` | Denied (`403 Forbidden`) |
| `cashier` | Denied (`403 Forbidden`) |
| `customer` / Unauthenticated | Denied (`401 Unauthorized`) |

---

## 9. Order Flow

```text
[Kitchen: PREPARING ──▶ READY] ──(WS: order_ready)──▶ [Waiter: READY ──▶ SERVED] ──(WS: order_served)──▶ [Customer & Admin]
                                                                │
                                                   POST /waiter/request-bill/{id}
                                                                ▼
                                                    [Admin/Cashier: bill_requested]
```

---

## 10. Validation Rules

- `PATCH /waiter/orders/{id}/served`: Rejects any order not in `READY` status with `400 Bad Request`.
- `GET /waiter/orders?status=...`: Only `READY` and `SERVED` are valid waiter status filters (`400 Bad Request` otherwise).
- `PATCH /waiter/tables/{id}/status`: Validates `status` against `TableStatus` enum (`422` on invalid enum).
- `POST /waiter/request-bill/{order_id}`: Only allowed when `order.status == OrderStatus.SERVED` (`400 Bad Request` otherwise).
- All endpoints enforce `restaurant_id == current_user.restaurant_id` (`404 Not Found` for cross-tenant IDs).

---

## 11. Security

- JWT Bearer authentication via `require_roles(*WAITER_ROLES)`.
- Strict multi-tenant isolation on every order, table, and session lookup.
- WebSocket authentication enforced before accepting `/ws/waiter`.
- All dynamic values in `waiter.js` escaped with `escapeHtml()`.

---

## 12. Testing

Automated tests in `backend/tests/test_waiter.py`:
- `test_waiter_rbac_enforcement`: Verifies `waiter`, `manager`, `owner` access and `403`/`401` denial for `chef`, `cashier`, `customer`, and unauthenticated callers.
- `test_waiter_tenant_isolation`: Verifies restaurant 2 cannot view or mutate restaurant 1 orders/tables.
- `test_waiter_list_search_filter_and_table_status`: Verifies status/search filters and table status updates.
- `test_waiter_invalid_transitions_and_bill_rules`: Verifies `400` on serving `PLACED` orders and requesting bills before `SERVED`.
- `test_waiter_serve_order_and_bill_request_with_websocket_broadcasts`: Verifies `READY → SERVED`, `order_served`, `order_status_changed`, and `bill_requested` delivery across `waiter`, `admin`, and `customer` WebSockets.

---

## 13. QA Checklist

1. Log in at `/admin/login.html` as `waiter@spicegarden.com` (`Password123!`) and confirm redirect to `/waiter/index.html`.
2. Confirm the WebSocket badge turns **Live** (`ws-connected`).
3. Mark an order **Ready** in the Kitchen view and verify it appears automatically in the Waiter Portal without refreshing.
4. Click **Mark Served** on a `READY` order and verify it moves to `SERVED` and updates summary cards.
5. Click **Request Bill** on a `SERVED` order and confirm toast confirmation.
6. Change a table's status dropdown and verify persistence across page reload.
7. Test search by order/table number and status/table filters on mobile (`375px`) and desktop (`1280px`).

---

## 14. Future Improvements

- **Cashier & Payments (Phase 8)**: Complete `SERVED → COMPLETED` transitions, Razorpay checkout/webhooks, and GST invoice generation upon `bill_requested`.
- **Table Assistance Requests**: Add customer-initiated "Call Waiter" WebSocket alerts.

---

## 15. Assumptions

- Phases 1–6 (including `WebSocketManager`, `/ws/*`, and `order_transitions.py`) are implemented and operational.
- `COMPLETED` status transitions are deferred to the Cashier/Payments phase.
