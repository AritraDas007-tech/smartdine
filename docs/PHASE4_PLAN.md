# SmartDine AI — Phase 4 Implementation Plan & Architecture: Customer Ordering

**Document Version:** 2.0  
**Status:** Implemented  
**Scope:** Phase 4 public customer ordering flow (QR → Table Session → Public Menu → Cart → Order Placement → Live/Polled Order Tracking & Cancel), per-IP rate limiting, and plain HTML/CSS/JS customer frontend.

---

## 1. Overview

Phase 4 delivers the **public-facing customer ordering flow** used by diners at a table:
- **Backend (`backend/app/api/public_sessions.py`, `app/utils/rate_limiter.py`, `app/schemas/public.py`)**: Table session creation/reuse from signed QR tokens, public menu retrieval, server-side order pricing & creation (with WebSocket `order_created` notifications), order listing/detail, cancellation while `PLACED`, and per-IP sliding-window rate limiting.
- **Single-Server Deployment**: Both the API and `frontend/customer/` are served on the same origin by FastAPI (`uvicorn app.main:app --reload`).
- **QR Entry URL**: `/customer/?t=<table_token>` (or `{FRONTEND_BASE_URL}/customer/?t=<table_token>` when configured).
- **Database**: Reuses the existing `table_sessions`, `orders`, `order_items`, `tables`, `categories`, `menu_items`, and `modifiers` models from Phase 2/3 without schema changes.

---

## 2. Files Created / Modified

### Backend (`backend/`)
| Path | Purpose |
|------|---------|
| `app/api/public_sessions.py` | Public endpoints: `POST /public/sessions`, `GET /public/menu`, `POST /public/orders`, `GET /public/orders`, `GET /public/orders/{order_id}`, `DELETE /public/orders/{order_id}`. |
| `app/schemas/public.py` | Pydantic v2 request/response schemas (`SessionCreate`, `SessionResponse`, `MenuResponse`, `OrderCreate`, `OrderResponse`, `OrderDetailResponse`). |
| `app/utils/rate_limiter.py` | Thread-safe in-memory per-IP sliding-window `RateLimiter` and `rate_limit` FastAPI dependency (`X-RateLimit-Remaining`, `429` + `Retry-After`). |
| `app/api/deps.py` | `get_public_user` dependency validating customer session JWT (`type == "session"`). |
| `app/core/security.py` | `create_session_token(session_id, restaurant_id, table_id, expires_at)`. |
| `app/core/config.py` | `SESSION_TIMEOUT_HOURS` (default `3`) and `RATE_LIMIT_PER_MIN` (default `30`). |
| `app/main.py` | Registered `public_sessions_router`. |
| `tests/test_public_sessions.py` | Pytest suite covering sessions, menu, server-side pricing, validation, cross-session isolation, expiry, cancellation, and rate limiting. |

### Frontend (`frontend/`)
| Path | Purpose |
|------|---------|
| `shared/api.js` | Added `publicRequest()` wrapper using `smartdine_session_token` Bearer auth and `401` session cleanup. |
| `customer/index.html`, `index.css`, `index.js` | Reads `?t=` QR token, calls `POST /public/sessions`, stores session token/metadata, redirects to `menu.html` (and preserves Phase 1 health check when opened directly). |
| `customer/menu.html`, `menu.css`, `menu.js` | Mobile-first menu with category tabs, search, veg-only filter, item detail modal with modifiers/quantity, and floating cart bar. |
| `customer/cart.html`, `cart.css`, `cart.js` | Cart editor (`localStorage` `smartdine_cart`), quantity controls, special instructions, GST/total breakdown, and `POST /public/orders`. |
| `customer/track.html`, `track.css`, `track.js` | Order status step tracker (`PLACED → ACCEPTED → PREPARING → READY → SERVED`), cancel while `PLACED`, WebSocket `order_status_changed` + 5s polling fallback. |
| `customer/payment.html`, `payment.css`, `payment.js` | Session bill summary and Phase 8 Razorpay checkout placeholder. |

---

## 3. Database Usage

Reuses `TableSession` in `app/models/table.py` (`table_sessions` table):
- `id`, `restaurant_id`, `table_id`, `session_token`, `customer_name`, `customer_phone`, `status` (`active`, `completed`, `expired`), `expires_at`, `created_at`, `updated_at`.
- `Order` (`orders`) links via `table_session_id` (`ForeignKey("table_sessions.id", ondelete="RESTRICT")`) and stores `order_number`, `status`, `subtotal`, `tax_amount`, `discount_amount`, `total_amount`, and `special_notes`.

---

## 4. Public API Specification

### 4.1 Token Types
| Token | Claims | Expiration |
|-------|--------|------------|
| **QR token** | `sub: "table_qr"`, `restaurant_id`, `table_id`, `qr_version` | Non-expiring, version-checked against `table.qr_code_token` |
| **Session token** | `sub: "<session_id>"`, `type: "session"`, `restaurant_id`, `table_id`, `exp` | `SESSION_TIMEOUT_HOURS` (default `3` hours) |

### 4.2 Endpoints
All `/public/*` routes in `public_sessions.py` apply `dependencies=[Depends(rate_limit)]`.

1. **`POST /public/sessions`** (No Bearer auth)
   - Request: `{ "qr_token": "<jwt>" }`
   - Validates QR signature, active restaurant & table, and `table.qr_code_token == qr_version` (`410 Gone` if regenerated).
   - Reuses an existing active `TableSession` for the table where `expires_at > now`, or creates a new one.
   - Response (`200`): `{ "session_token", "restaurant_name", "table_number", "expires_at" }`.

2. **`GET /public/menu`** (Bearer session token)
   - Returns active `categories` (sorted by `display_order`) and available/active `items` with grouped `modifiers` (`{ name, options: [{ id, name, price }] }`), string `price` and `gst_rate`, `veg`, `category_id`, `image_url`.

3. **`POST /public/orders`** (Bearer session token)
   - Request: `{ "items": [{ "menu_item_id": 1, "quantity": 2, "modifiers": [{ "modifier_id": 5 }] }], "special_notes": "..." }`
   - Server-side validation: item active & available in caller's restaurant (`400`), quantity `1..20` (`422`), no duplicate modifiers (`400`), modifiers active/available and belong to the item (`400`).
   - Server-side `Decimal` calculation:
     ```python
     unit_price = item.price + sum((m.price_delta for m in modifiers), Decimal("0.00"))
     unit_gst = (unit_price * item.gst_rate / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
     line_base = unit_price * line.quantity
     line_gst = unit_gst * line.quantity
     ```
   - Persists `Order` (`PLACED`) + `OrderItem` rows and emits `ws_manager.emit_order_created(...)`.
   - Response (`201`): `{ "order_id", "order_number", "status": "PLACED", "total", "created_at" }`.

4. **`GET /public/orders`** (Bearer session token)
   - Returns session orders newest-first.

5. **`GET /public/orders/{order_id}`** (Bearer session token)
   - Returns order summary + `items` list for the caller's session (`404` for other sessions).

6. **`DELETE /public/orders/{order_id}`** (Bearer session token)
   - Cancels order (`PLACED → CANCELLED`) and emits `order_status_changed`. Rejects non-`PLACED` orders with `400`.

### 4.3 Rate Limiting
- `backend/app/utils/rate_limiter.py`: Per-IP sliding window (`RATE_LIMIT_PER_MIN=30` per 60s), sets `X-RateLimit-Remaining`, and raises `429 Too Many Requests` with `Retry-After` when exceeded.

---

## 5. Verification

Run Phase 4 tests:
```powershell
d:\smartdine\.venv\Scripts\pytest.exe backend/tests/test_public_sessions.py -v
```
Covered scenarios:
- Session creation, active session reuse, tampered QR rejection (`400`), regenerated QR rejection (`410`)
- Auth enforcement on `/public/menu` (`401` missing token, `401` staff access token, `401` expired session token)
- Menu payload structure with string `Decimal` prices & GST
- Server-side price/GST calculation & client price tampering ignored
- Quantity bounds (`0`, `21` → `422`), unavailable/unknown/cross-restaurant items (`400`), invalid modifier ownership (`400`)
- Order list, order detail, cross-session isolation (`404`), cancel when `PLACED`, cancel rejection after `ACCEPTED` (`400`)
- Rate limiter enforcement (`429` + `Retry-After`)
