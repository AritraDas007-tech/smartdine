# SmartDine AI — Phase 5 Implementation Plan & Architecture: Kitchen Display System (KDS)

**Document Version:** 1.0  
**Status:** Implemented (Polling KDS Foundation + Transition Validation)  
**Scope:** Phase 5 Kitchen Module backend API, strict order status transition validation, mobile-first Kitchen Display frontend (`frontend/kitchen/`), and automated pytest test suites.

---

## 1. Phase 5 Overview

Phase 5 delivers the **Kitchen Display System (KDS)** for restaurant kitchen staff (`chef` and `manager` roles). It connects incoming customer orders (`Order` and `OrderItem` records) to a dedicated, tenant-isolated backend API and a mobile-first, 4-column Kanban frontend.

Kitchen staff can view active orders sorted oldest-first (FIFO), search and filter tickets, monitor live preparation timers, and advance orders through the validated preparation lifecycle (`PLACED → ACCEPTED → PREPARING → READY → SERVED`).

---

## 2. Objectives

1. **Kitchen Order Queue API**: Provide a tenant-scoped endpoint to list active kitchen orders (`PLACED`, `ACCEPTED`, `PREPARING`, `READY`) ordered FIFO with table numbers, line items, modifiers, and special notes.
2. **Strict Lifecycle State Machine**: Enforce valid forward-only status transitions (`PLACED → ACCEPTED → PREPARING → READY → SERVED`) in a reusable service module and reject invalid/skipped/backward transitions with `400 Bad Request`.
3. **Role-Based Access Control (RBAC)**: Restrict all kitchen endpoints strictly to `chef` and `manager` roles; deny `waiter`, `owner`, `cashier`, and customer/unauthenticated requests.
4. **Multi-Tenant Isolation**: Scope every database query and mutation by `Order.restaurant_id == current_user.restaurant_id`.
5. **Mobile-First Kitchen Frontend**: Build a responsive, zero-dependency HTML5/CSS3/vanilla ES6+ dashboard under `frontend/kitchen/` with search, status filtering, live preparation timers, loading skeletons, empty states, and 10-second auto-refresh.
6. **Automated Verification**: Cover RBAC, tenant isolation, active filtering, and all 49 `(current_status, target_status)` transition pairs with `pytest`.

---

## 3. Folder / File Changes

```text
smartdine/
├── backend/
│   ├── app/
│   │   ├── main.py                              # Registered kitchen_router
│   │   ├── api/
│   │   │   └── kitchen.py                       # Kitchen API router (/kitchen/orders...)
│   │   ├── schemas/
│   │   │   └── kitchen.py                       # KitchenOrderRead, KitchenOrderItemRead
│   │   └── services/
│   │       └── order_transitions.py             # ALLOWED_ORDER_TRANSITIONS & validator
│   └── tests/
│       ├── test_kitchen.py                      # Kitchen API, RBAC & tenancy tests
│       └── test_order_transitions.py            # 49-pair transition matrix & lifecycle tests
├── frontend/
│   └── kitchen/
│       ├── index.html                           # Mobile-first 4-column KDS page
│       ├── kitchen.css                          # Responsive board, badges, timers, skeletons
│       └── kitchen.js                           # Polling, search, filter, sort, timer & actions
└── docs/
    └── PHASE5_PLAN.md                           # This Phase 5 documentation
```

---

## 4. Backend Architecture

The Phase 5 backend follows the layered FastAPI + SQLAlchemy 2.x + Pydantic v2 structure established in Phases 1–4:

- **API Layer (`app/api/kitchen.py`)**: Handles HTTP routing, query parameter parsing, RBAC (`require_roles`), and response serialization. Uses a shared `_kitchen_order_query()` helper with `joinedload(Order.order_items)` and `joinedload(Order.table_session).joinedload(TableSession.table)` to prevent N+1 queries.
- **Service Layer (`app/services/order_transitions.py`)**: Encapsulates the order status state machine (`ALLOWED_ORDER_TRANSITIONS` and `validate_order_transition()`), decoupled from HTTP routing so future modules (e.g. Waiter or WebSockets) can reuse the same validation rules.
- **Schema Layer (`app/schemas/kitchen.py`)**: Defines `KitchenOrderItemRead` and `KitchenOrderRead` with `ConfigDict(from_attributes=True)` and `Decimal` monetary fields.
- **Persistence Layer**: Reuses existing `Order`, `OrderItem`, `OrderStatus`, `TableSession`, and `Table` SQLAlchemy models without schema alterations.

---

## 5. Kitchen Module Architecture (Frontend)

The frontend under `frontend/kitchen/` uses plain HTML5, CSS3 (reusing CSS variables from `shared/base.css`), and ES6+ modules with zero inline CSS or inline JavaScript:

- **Authentication Guard**: Calls `requireAuth(['chef', 'manager'])` from `shared/auth.js` on load; redirects unauthorized or unauthenticated users.
- **Data Fetching & Token Refresh**: Uses `apiRequest()` from `shared/api.js` for automatic `Bearer` header injection and `401` refresh-token retry.
- **4-Column Kanban Board**: Organizes tickets into **Pending** (`PLACED`), **Accepted** (`ACCEPTED`), **Preparing** (`PREPARING`), and **Ready** (`READY`).
- **Client-Side Enhancements**:
  - Instant search across order number, table number, dish names, and special notes.
  - Status filter chips (`All Active`, `Pending`, `Accepted`, `Preparing`, `Ready`) with single-column focus mode.
  - Explicit oldest-first FIFO sorting (`created_at` ascending, `id` tie-breaker).
  - Live 1-second preparation timer per card with warning (`>= 15m`) and urgent (`>= 25m`) visual states.
  - Shimmering loading skeletons on initial load, empty-column and global-filter empty states, and toast notifications via `shared/utils.js`.
  - Background polling every `10000 ms` with an `isFetching` concurrency guard.

---

## 6. API Endpoints

All endpoints are mounted under `/kitchen` and require a valid staff JWT access token (`Authorization: Bearer <token>`).

| Method | Endpoint | Allowed Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/kitchen/orders` | `chef`, `manager` | List active orders (`PLACED`, `ACCEPTED`, `PREPARING`, `READY`) ordered FIFO. Optional `?status=` filter. |
| `POST` | `/kitchen/orders/{order_id}/accept` | `chef`, `manager` | Transition order `PLACED → ACCEPTED`. |
| `POST` | `/kitchen/orders/{order_id}/preparing` | `chef`, `manager` | Transition order `ACCEPTED → PREPARING`. |
| `POST` | `/kitchen/orders/{order_id}/ready` | `chef`, `manager` | Transition order `PREPARING → READY`. |
| `POST` | `/kitchen/orders/{order_id}/serve` | `chef`, `manager` | Transition order `READY → SERVED`. |

### Example Response (`GET /kitchen/orders` & `POST /kitchen/orders/{id}/accept`)
```json
{
  "id": 12,
  "restaurant_id": 1,
  "table_session_id": 4,
  "table_number": "T2",
  "order_number": "KD-9A1B2C3D",
  "status": "ACCEPTED",
  "special_notes": "No onions",
  "total_amount": "210.00",
  "created_at": "2026-12-16T13:15:00Z",
  "updated_at": "2026-12-16T13:16:10Z",
  "items": [
    {
      "id": 25,
      "menu_item_id": 3,
      "item_name": "Paneer Tikka",
      "quantity": 2,
      "unit_price": "100.00",
      "subtotal": "200.00",
      "selected_modifiers": [
        { "name": "Extra Spicy", "price_delta": "0.00" }
      ]
    }
  ]
}
```

---

## 7. RBAC Rules

| Role | `GET /kitchen/orders` | `POST .../accept\|preparing\|ready\|serve` | Notes |
| :--- | :--- | :--- | :--- |
| `chef` | Allowed (`200`) | Allowed (`200`) | Primary KDS user |
| `manager` | Allowed (`200`) | Allowed (`200`) | Supervisory override |
| `waiter` | Denied (`403`) | Denied (`403`) | Cannot access kitchen endpoints |
| `owner` | Denied (`403`) | Denied (`403`) | Kitchen updates restricted to chef & manager |
| `cashier` | Denied (`403`) | Denied (`403`) | Billing role only |
| `customer` (session JWT) | Denied (`401`) | Denied (`401`) | Rejected by `get_current_user` (`type != "access"`) |
| Unauthenticated | Denied (`401`) | Denied (`401`) | Missing Bearer token |

---

## 8. Order Status Flow

```text
PLACED ──▶ ACCEPTED ──▶ PREPARING ──▶ READY ──▶ SERVED
```

- **Active Kitchen Queue (`GET /kitchen/orders`)**: Includes `PLACED`, `ACCEPTED`, `PREPARING`, `READY`.
- **Excluded from Kitchen Queue**: `SERVED`, `COMPLETED`, `CANCELLED`.

---

## 9. Validation Rules

1. **Strict State Machine (`ALLOWED_ORDER_TRANSITIONS`)**:
   - `PLACED` may only transition to `ACCEPTED`.
   - `ACCEPTED` may only transition to `PREPARING`.
   - `PREPARING` may only transition to `READY`.
   - `READY` may only transition to `SERVED`.
   - `SERVED`, `COMPLETED`, and `CANCELLED` have no allowed transitions in this flow.
2. **Status Query Filter (`GET /kitchen/orders?status=...`)**:
   - Must be a valid `OrderStatus` enum value AND one of `PLACED`, `ACCEPTED`, `PREPARING`, `READY`.
   - Passing `SERVED`, `COMPLETED`, or `CANCELLED` returns `400 Bad Request`.
3. **Tenant Ownership**:
   - `Order.id` is always queried together with `Order.restaurant_id == current_user.restaurant_id`.

---

## 10. Database Changes

**None.** Phase 5 reuses the existing `orders`, `order_items`, `table_sessions`, and `tables` tables created in Phase 2 (`390b9e752322_initial_phase2_schema.py`). No Alembic migration was required.

---

## 11. Security Considerations

- **JWT & Role Enforcement**: Every endpoint uses `Depends(require_roles(UserRole.chef, UserRole.manager))`, which delegates to `get_current_user` (`type == "access"`, active user check). Customer session tokens (`type == "session"`) are rejected with `401 Unauthorized`.
- **Cross-Tenant Isolation**: Orders belonging to another restaurant return `404 Not Found` (preventing both unauthorized access and cross-tenant ID enumeration).
- **XSS Prevention**: `kitchen.js` passes all server-derived text (`order_number`, `table_number`, `item_name`, `selected_modifiers`, `special_notes`, `status`) through `escapeHtml()` before DOM insertion.
- **No Inline Code**: `kitchen/index.html` contains zero inline `<style>` or `<script>` blocks.

---

## 12. Error Handling

| HTTP Status | Condition |
| :--- | :--- |
| `400 Bad Request` | Invalid/out-of-order status transition, or non-kitchen `?status=` query filter |
| `401 Unauthorized` | Missing, expired, invalid, or non-staff (`session`) JWT token |
| `403 Forbidden` | Authenticated staff user whose role is not `chef` or `manager` (or inactive account) |
| `404 Not Found` | Order ID does not exist or belongs to a different restaurant |
| `422 Unprocessable Entity` | Non-integer `order_id` path parameter or invalid enum string in `?status=` |

On the frontend, API failures display an accessible `role="alert"` error banner (`#kitchen-error`), show an error toast, and restore action buttons to their enabled state.

---

## 13. Testing Strategy

Automated tests are implemented using `pytest` and FastAPI `TestClient`:

1. **`backend/tests/test_kitchen.py`** (5 tests):
   - `test_list_active_kitchen_orders`: Verifies `chef` and `manager` listing, exclusion of `SERVED`/`CANCELLED` orders, `?status=PLACED` filtering, and `400` on `?status=SERVED`.
   - `test_kitchen_status_transitions_success`: Verifies `PLACED → ACCEPTED → PREPARING → READY` across `chef` and `manager`.
   - `test_kitchen_invalid_status_transitions`: Verifies `400` on invalid transitions from `READY` and `CANCELLED`.
   - `test_kitchen_rbac_denied_roles`: Verifies `403` for `waiter`, `owner`, `cashier`, and `401` for customer session tokens and unauthenticated callers across all endpoints.
   - `test_kitchen_cross_restaurant_isolation`: Verifies restaurant 2 `manager` sees no restaurant 1 orders and gets `404` on mutations.
2. **`backend/tests/test_order_transitions.py`** (50 tests):
   - `test_validate_order_transition_matrix`: Parametrized unit test over all `7 × 7 = 49` `(OrderStatus, OrderStatus)` pairs.
   - `test_full_lifecycle_transitions_and_invalid_rejections`: Full API lifecycle `PLACED → ACCEPTED → PREPARING → READY → SERVED` plus invalid transition checks at every stage and `404` on missing order.

Run command:
```powershell
d:\smartdine\.venv\Scripts\pytest.exe -v
```

---

## 14. Manual QA Checklist

1. **Chef Login Redirect**: Log in at `/admin/login.html` with `chef@spicegarden.com` / `Password123!` and confirm automatic redirect to `/kitchen/index.html`.
2. **RBAC Guard**: Log in as `waiter@spicegarden.com` and navigate to `/kitchen/index.html`; confirm access is denied and redirected.
3. **Loading Skeleton & Board Render**: Open `/kitchen/index.html` and verify skeleton cards appear briefly before rendering the 4 columns (`Pending`, `Accepted`, `Preparing`, `Ready`).
4. **Search & Status Filter**: Type an order number, table number, or dish name into the search box; toggle status filter chips (`Pending`, `Preparing`, etc.) and verify single-column focus and `Reset Filters` empty state.
5. **FIFO Order & Live Timer**: Verify oldest orders appear at the top of each column and the `Elapsed: mm:ss` timer increments every second.
6. **Status Transitions**: Click **Accept Order**, **Start Preparing**, and **Mark Ready**; verify toast notifications, column movement, and persistence after page reload.
7. **Auto-Refresh**: Create/update an order externally and wait 10 seconds; verify the board updates automatically without a full page reload.
8. **Responsive Layout**: Test at `375px` (mobile 1-col), `768px` (tablet 2-col), and `1280px` (desktop 4-col) viewports.

---

## 15. Future Improvements

- **WebSocket Real-Time Updates**: Replace or augment the 10-second polling interval in `kitchen.js` with native WebSockets (`shared/websocket.js`) for instant order push notifications and audio alerts on new `PLACED` tickets.
- **Waiter Portal Integration**: Build `frontend/waiter/` and dedicated waiter endpoints so waiters receive real-time `READY` notifications and trigger `READY → SERVED`.
- **Preparation Time Warnings**: Use each `MenuItem.preparation_time_minutes` to compute per-order target prep thresholds rather than fixed 15/25-minute defaults.

---

## 16. Assumptions

- Phases 1–4 (Auth, RBAC, Admin Menu/Tables, Customer Ordering) are completed and seeded with `spice-garden` restaurant, staff accounts (`chef@spicegarden.com`, `manager@spicegarden.com`, etc.), tables, and menu items.
- Backend runs on `http://127.0.0.1:8000` and frontend is served on `http://localhost:8080` via `python -m http.server 8080 --directory frontend`.
- Until WebSockets are introduced, 10-second polling provides sufficient near-real-time synchronization for the Kitchen Display.

---

## 17. Deployment Notes

1. **Start Backend**:
   ```powershell
   cd d:\smartdine\backend
   d:\smartdine\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
2. **Start Frontend**:
   ```powershell
   python -m http.server 8080 --directory d:\smartdine\frontend
   ```
3. **Access KDS**: Open `http://localhost:8080/admin/login.html` and sign in as Chef (`chef@spicegarden.com`) or Manager (`manager@spicegarden.com`).
4. **No New Dependencies or Migrations**: Existing `.venv` packages and database schema require no additional installs or `alembic upgrade` steps.
