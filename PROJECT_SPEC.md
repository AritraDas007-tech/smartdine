# SmartDine AI - Build Spec

## Product
QR-based restaurant ordering and management system. Each table has a unique QR.
Customer scans -> menu opens linked to the table -> orders -> kitchen sees it live
-> waiter notified when ready -> customer pays online -> digital invoice.

## Stack (do not change without asking)
- Frontend: plain HTML5, CSS3, and vanilla JavaScript (ES6+).
  NO React, NO TypeScript, NO build tools, NO npm frameworks.
  Mobile-first responsive design (Flexbox/Grid, CSS variables).
  Use the Fetch API for REST calls and the native WebSocket API for realtime.
- Backend: Python FastAPI, SQLAlchemy + Alembic, Pydantic v2
- DB: SQLite (dev), MySQL 8 (production)
- Realtime: FastAPI WebSockets
- Auth: JWT (access + refresh), role-based access control
- Payments: Razorpay (Checkout.js script from Razorpay CDN)
- Deployment: Single FastAPI server (Uvicorn serving API, WebSockets, and static frontend)

## Frontend rules
- Keep code simple, well commented, and beginner-friendly.
- Separate files: one HTML, one CSS, and one JS file per page.
- Shared code goes in /frontend/shared (api.js, auth.js, utils.js, styles.css).
- No inline styles or inline scripts.
- Escape all user-generated text before inserting it into the DOM (prevent XSS).

## Roles
customer (no login, table session token), chef, waiter, cashier, manager, owner

## Order status flow
PLACED -> ACCEPTED -> PREPARING -> READY -> SERVED -> COMPLETED
(CANCELLED allowed only before PREPARING)

## Core tables
restaurants, users, tables, table_sessions, categories, menu_items,
modifiers, orders, order_items, payments, invoices, reviews, inventory_items

## Rules
- Multi-tenant: every table has restaurant_id
- QR encodes a signed token, not a plain table number
- A table session expires after inactivity; orders require a valid session
- Never store card data; verify Razorpay signatures server-side
- Payment confirmed only via webhook/verification, never by the client alone
- Invoices must include GST fields
- Every endpoint validated, typed, and covered by tests
- Write clean, commented, production-quality code

## Folder structure
/backend (app/api, models, schemas, services, core, tests)
/frontend
  /shared      (api.js, auth.js, websocket.js, utils.js, base.css)
  /customer    (index.html, menu.html, cart.html, track.html, payment.html)
  /kitchen     (index.html, kitchen.js, kitchen.css)
  /waiter      (index.html, waiter.js, waiter.css)
  /admin       (login.html, dashboard.html, menu.html, tables.html, orders.html, analytics.html)
/docs