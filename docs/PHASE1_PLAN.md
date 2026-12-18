# SmartDine AI — Phase 1 Implementation Plan (Local Python / SQLite)

**Scope:** Phase 1 foundation only (folder structure, local Python environment with SQLite (dev) / MySQL (prod) via SQLAlchemy, FastAPI backend with `/health` endpoint, CORS, `frontend/customer/index.html` connectivity check, `.env.example`, `.gitignore`, and `README.md`).  
**Out of scope:** Docker, Nginx, Phase 2+ database tables/migrations, authentication, QR tokens, menu/order/payment logic, WebSocket handlers.

---

## 1. Exact Folder and File Structure

Aligned with `PROJECT_SPEC.md`:

```text
smartdine/
├── .env.example
├── .gitignore
├── PROJECT_SPEC.md
├── README.md
├── docs/
│   └── PHASE1_PLAN.md
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                  # FastAPI app, CORS middleware, router mounting
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   └── health.py            # GET /health endpoint (API + DB connectivity check)
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   └── config.py            # Pydantic v2 settings (env vars, DB URL, CORS origins)
│   │   ├── models/
│   │   │   └── __init__.py          # Placeholder for Phase 2 SQLAlchemy models
│   │   ├── schemas/
│   │   │   └── __init__.py          # Placeholder for Phase 2 Pydantic schemas
│   │   └── services/
│   │       └── __init__.py          # Placeholder for Phase 2 business services
│   └── tests/
│       ├── __init__.py
│       └── test_health.py           # Pytest tests for GET /health and CORS headers
└── frontend/
    ├── shared/
    │   ├── base.css                 # CSS variables, reset, mobile-first base layout
    │   ├── api.js                   # Fetch API wrapper (base URL, JSON handling, errors)
    │   ├── auth.js                  # Placeholder stub for future JWT/session helpers
    │   ├── websocket.js             # Placeholder stub for future native WebSocket helper
    │   └── utils.js                 # DOM escaping (XSS prevention) and small utilities
    ├── customer/
    │   ├── index.html               # Phase 1 health-check landing page (no inline CSS/JS)
    │   ├── index.css                # Mobile-first page styles for customer/index.html
    │   ├── index.js                 # Calls GET /health via fetch() and renders status
    │   ├── menu.html                # Phase 1 placeholder
    │   ├── cart.html                # Phase 1 placeholder
    │   ├── track.html               # Phase 1 placeholder
    │   └── payment.html             # Phase 1 placeholder
    ├── kitchen/
    │   ├── index.html               # Phase 1 placeholder
    │   ├── kitchen.css              # Phase 1 placeholder
    │   └── kitchen.js               # Phase 1 placeholder
    ├── waiter/
    │   ├── index.html               # Phase 1 placeholder
    │   ├── waiter.css               # Phase 1 placeholder
    │   └── waiter.js                # Phase 1 placeholder
    └── admin/
        ├── login.html               # Phase 1 placeholder
        ├── dashboard.html           # Phase 1 placeholder
        ├── menu.html                # Phase 1 placeholder
        ├── tables.html              # Phase 1 placeholder
        ├── orders.html              # Phase 1 placeholder
        └── analytics.html           # Phase 1 placeholder
```

---

## 2. Server Architecture

- **Backend**: FastAPI running locally on `http://127.0.0.1:8000` via Uvicorn.
  - Database: SQLite by default in development via `sqlite:///./smartdine.db`, dynamically swappable to MySQL via `DATABASE_URL` in `.env`.
  - CORS: Configured via `CORSMiddleware` to allow origins `http://localhost:8080` and `http://127.0.0.1:8080`.
- **Frontend**: Plain static HTML/CSS/JS served locally on `http://localhost:8080` via Python's built-in static server:
  ```powershell
  python -m http.server 8080 --directory frontend
  ```
  Customer entry page: `http://localhost:8080/customer/index.html` (or `http://localhost:8080/customer/`).

---

## 3. Environment Variables (`.env.example`)

```dotenv
APP_NAME=SmartDine AI
APP_ENV=development
BACKEND_HOST=127.0.0.1
BACKEND_PORT=8000

# Database URL - SQLite for dev, switch to MySQL for production without code changes
# Development (SQLite):
DATABASE_URL=sqlite:///./smartdine.db
# Production (MySQL):
# DATABASE_URL=mysql+pymysql://user:password@localhost:3306/smartdine

# Allowed frontend origins for CORS (comma-separated)
CORS_ORIGINS=http://localhost:8080,http://127.0.0.1:8080
```
