# SmartDine AI — Phase 6 Implementation Plan & Architecture: Real-Time Communication Foundation

**Document Version:** 1.0  
**Status:** Implemented  
**Scope:** Phase 6 native FastAPI WebSocket connection manager, authenticated WebSocket endpoints (`kitchen`, `waiter`, `admin`, `customer`), Phase 5 Kitchen API broadcast integration, reusable `frontend/shared/websocket.js` client, and automated WebSocket tests.

---

## 1. Overview

Phase 6 establishes the **Real-Time Communication Foundation** for SmartDine AI using **FastAPI native WebSockets** on the backend and the **native browser WebSocket API** on the frontend (`frontend/shared/websocket.js`). No external message brokers (Redis/Celery) or Socket.IO dependencies are introduced.

Every restaurant tenant maintains isolated real-time channels across four connection groups (`kitchen`, `waiter`, `admin`, and `customer` table sessions). Phase 5 Kitchen status transitions now emit live events automatically to all relevant connected clients.

---

## 2. Objectives

1. **Tenant-Isolated WebSocket Manager**: Build a centralized `WebSocketManager` managing active sockets per `restaurant_id`, staff group, and customer `table_session_id`.
2. **Authenticated Connections**: Validate staff access JWTs and customer session JWTs during WebSocket connection setup and reject unauthorized clients with WebSocket close code `1008`.
3. **Duplicate & Stale Connection Prevention**: Replace duplicate connections for the same client key cleanly and prune broken sockets automatically during broadcasts.
4. **Heartbeat Support**: Handle client `ping` heartbeats with `pong` responses to keep connections healthy.
5. **Kitchen API Integration**: Broadcast real-time events whenever an order transitions in `POST /kitchen/orders/{id}/accept|preparing|ready|serve`.
6. **Reusable Frontend Client**: Upgrade `frontend/shared/websocket.js` with auto-connect, exponential-backoff reconnect, auth token injection, event subscription/dispatch, and graceful disconnect handling.
7. **Automated Verification**: Cover connections, auth failures, tenant isolation, multi-client broadcasts, and disconnect cleanup in `pytest`.

---

## 3. Folder / File Changes

```text
smartdine/
├── backend/
│   ├── app/
│   │   ├── main.py                              # Registered ws_router
│   │   ├── api/
│   │   │   ├── kitchen.py                       # Integrated ws_manager broadcasts on status transitions
│   │   │   └── ws.py                            # WS /ws/kitchen, /ws/waiter, /ws/admin, /ws/customer
│   │   └── services/
│   │       └── websocket_manager.py             # WebSocketManager & singleton ws_manager
│   └── tests/
│       └── test_websocket.py                    # WebSocket auth, isolation, broadcast & cleanup tests
├── frontend/
│   └── shared/
│       └── websocket.js                         # SmartDineWebSocket class & factory helpers
└── docs/
    └── PHASE6_PLAN.md                           # This Phase 6 documentation
```

---

## 4. Architecture

```text
┌───────────────────────────┐         WS ?token=<JWT>         ┌─────────────────────────────┐
│  Frontend Clients         │ ───────────────────────────────▶ │  FastAPI WS Router (/ws/*)  │
│  (shared/websocket.js)    │ ◀─────────────────────────────── │  app/api/ws.py              │
└───────────────────────────┘      JSON Event Envelopes        └──────────────┬──────────────┘
                                                                              │
                                                                 auth & group │ register /
                                                                   cleanup    ▼
┌───────────────────────────┐    await ws_manager.emit_...()   ┌─────────────────────────────┐
│  REST APIs (kitchen.py)   │ ───────────────────────────────▶ │  WebSocketManager           │
│  accept/preparing/ready/  │                                  │  - _group_connections       │
│  serve                    │                                  │  - _session_connections     │
└───────────────────────────┘                                  └─────────────────────────────┘
```

---

## 5. WebSocket Manager Design

`WebSocketManager` (`backend/app/services/websocket_manager.py`) maintains two in-memory registries:

1. **Staff Group Registry (`_group_connections`)**:
   - Structure: `Dict[int, Dict[str, Dict[str, WebSocket]]]` (`restaurant_id → group_name → client_key → WebSocket`).
   - Supported groups: `"kitchen"`, `"waiter"`, `"admin"`.
   - `client_key`: `f"user:{user.id}"`.
2. **Customer Session Registry (`_session_connections`)**:
   - Structure: `Dict[int, Dict[int, Dict[str, WebSocket]]]` (`restaurant_id → session_id → client_key → WebSocket`).
   - `client_key`: `f"session:{session.id}:{client_id or 'default'}"` so multiple diners at a table can optionally pass distinct `client_id` values while preventing duplicate tabs/reconnects from leaking sockets.

**Key Manager Capabilities**:
- **Duplicate Prevention**: If `client_key` already has an active socket, the older socket is closed (`code=1000`) and replaced.
- **Identity-Safe Disconnects**: `disconnect_group` / `disconnect_customer_session` only deletes an entry if `group_clients.get(client_key) is websocket`, ensuring an old socket's `finally` block never removes a newly connected replacement socket.
- **Dead-Socket Pruning**: During `broadcast_to_group` and `broadcast_to_customer_session`, any socket that raises on `send_json` is collected and cleaned up immediately without interrupting delivery to other clients.

---

## 6. Authentication Flow

| Endpoint | Token Type | Allowed Roles / Validation | Client Key |
| :--- | :--- | :--- | :--- |
| `WS /ws/kitchen` | Staff `access` JWT | `chef`, `manager` | `user:{user_id}` |
| `WS /ws/waiter` | Staff `access` JWT | `waiter`, `manager` | `user:{user_id}` |
| `WS /ws/admin` | Staff `access` JWT | `owner`, `manager`, `cashier` | `user:{user_id}` |
| `WS /ws/customer` | Customer `session` JWT | `type == "session"` and active `TableSession` in DB | `session:{session_id}:{client_id}` |

Tokens are extracted from `?token=<jwt>` (standard browser WebSocket compatible) or `Authorization: Bearer <jwt>` header. Any missing, expired, malformed, wrong-type, or unauthorized-role token is closed immediately with **`1008` (`WS_1008_POLICY_VIOLATION`)**.

---

## 7. Event Types

All server messages use a standardized JSON envelope:
```json
{
  "event": "order_ready",
  "data": { "id": 12, "order_number": "KD-9A1B2C3D", "status": "READY", "..." : "..." },
  "timestamp": "2026-12-16T13:37:00.000000+00:00"
}
```

| Target Group | Supported Events |
| :--- | :--- |
| **Kitchen** | `order_created`, `order_accepted`, `order_preparing`, `order_ready` |
| **Waiter** | `order_ready`, `order_served` |
| **Admin** | `order_created` *(plus `payment_completed` reserved for Phase 7)* |
| **Customer Session** | `order_status_changed` |
| **System Heartbeat** | `pong` (reply to client `"ping"` or `{"type": "ping"}`) |

*(Payment execution events are intentionally not implemented in Phase 6.)*

---

## 8. Broadcast Logic

When `POST /kitchen/orders/{order_id}/accept|preparing|ready|serve` succeeds in `backend/app/api/kitchen.py`, it calls `await ws_manager.emit_order_status_changed(...)`:

- **`ACCEPTED`**: broadcasts `order_accepted` to `kitchen`, and `order_status_changed` to the order's `table_session_id`.
- **`PREPARING`**: broadcasts `order_preparing` to `kitchen`, and `order_status_changed` to the order's `table_session_id`.
- **`READY`**: broadcasts `order_ready` to both `kitchen` and `waiter`, and `order_status_changed` to the order's `table_session_id`.
- **`SERVED`**: broadcasts `order_served` to `waiter`, and `order_status_changed` to the order's `table_session_id`.

`ws_manager.emit_order_created(restaurant_id, order_data)` is also provided for `order_created` broadcasts to `kitchen` and `admin`.

---

## 9. Tenant Isolation

- Every staff socket is registered under `user.restaurant_id` derived from the verified database `User` record (never from client-supplied query params).
- Every customer socket is registered under `session.restaurant_id` and `session.id` verified against `TableSession` in the database.
- `broadcast_to_group(restaurant_id, ...)` and `broadcast_to_customer_session(restaurant_id, session_id, ...)` only look up dictionaries under that exact `restaurant_id`, making cross-restaurant leakage impossible.

---

## 10. Security Considerations

- **Pre-Accept Auth Gate**: `_authenticate_staff_ws` and `_authenticate_customer_ws` validate tokens and roles before `websocket.accept()` is called.
- **No Unauthenticated Broadcasts**: Unauthenticated sockets are never added to `ws_manager`.
- **No Reconnect Storms on Auth Failure**: `frontend/shared/websocket.js` detects WebSocket close code `1008` and stops automatic reconnection when the token or role is rejected.
- **Strict Role Separation**: Waiters cannot connect to `/ws/kitchen`, customers cannot connect to staff endpoints, and staff tokens cannot connect to `/ws/customer`.

---

## 11. Error Handling

- **Invalid/Expired JWT or Inactive User**: Socket closed with `1008` and descriptive reason.
- **Broken Client Socket During Broadcast**: `send_json` exceptions are caught per-client, and stale sockets are removed so healthy clients still receive events.
- **Frontend Network Drops**: `SmartDineWebSocket` dispatches `'error'` and `'disconnected'` events, stops heartbeat timers, and schedules exponential-backoff reconnects (`1s` up to `30s`).

---

## 12. Testing Strategy

Automated tests in `backend/tests/test_websocket.py`:
1. `test_ws_successful_connections_and_heartbeat`: Verifies `/ws/kitchen`, `/ws/waiter`, `/ws/admin`, and `/ws/customer` connect, respond to `ping` with `pong`, and clean up connection counts on disconnect.
2. `test_ws_authentication_and_role_failures`: Verifies missing tokens, tampered JWTs, wrong roles (waiter on kitchen), and cross-type tokens (customer on staff, staff on customer) are rejected.
3. `test_ws_broadcast_delivery_tenant_isolation_and_multiple_clients`: Connects chef, manager, waiter, customer session (restaurant 1), and manager (restaurant 2) simultaneously; triggers `accept`, `preparing`, `ready`, and `serve` via HTTP; verifies exact event delivery per role/session and zero leakage to restaurant 2.

---

## 13. Manual QA Checklist

1. Open `/kitchen/index.html` logged in as Chef and inspect Browser DevTools → Network → WS for `ws://127.0.0.1:8000/ws/kitchen?token=...` (`101 Switching Protocols`).
2. Verify periodic `{"type":"ping"}` frames receive `{"event":"pong"}` responses.
3. Trigger `POST /kitchen/orders/{id}/accept` (or click Accept in another tab) and confirm `order_accepted` arrives immediately on the WebSocket.
4. Temporarily stop the backend server and verify `SmartDineWebSocket` attempts exponential-backoff reconnection and reconnects when the server restarts.
5. Attempt to connect with an invalid token or wrong role and verify close code `1008` without an infinite reconnect loop.

---

## 14. Future Improvements

- **Wire Frontend Pages to `SmartDineWebSocket`**: Update `kitchen.js`, `waiter.js`, `customer/track.js`, and `admin` pages to subscribe to live events instead of (or in addition to) polling.
- **Payment Events**: Emit `payment_completed` to `admin` and `customer` upon Razorpay webhook/signature verification in Phase 7.
- **Multi-Worker Pub/Sub (Optional Production Scale)**: Swap in-memory `WebSocketManager` dictionaries for Redis Pub/Sub if deploying multiple Uvicorn worker processes.

---

## 15. Assumptions

- Single-process Uvicorn deployment in local/MVP environments (in-memory connection state).
- Staff and customer JWTs are signed with `settings.JWT_SECRET_KEY` and `settings.JWT_ALGORITHM`.
- Phases 1–5 are complete and functioning as verified by the existing pytest suite.
