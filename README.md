# SmartDine AI

QR-based restaurant ordering and management system. Customers scan a table-linked QR code to browse the menu, place orders, track kitchen preparation in real time, settle their bill, view their invoice, and optionally submit feedback.

---

## Tech Stack

- **Frontend**: Plain HTML5, CSS3, vanilla JavaScript (ES6+). No frameworks, no build tools, no npm.
- **Backend**: Python FastAPI with Pydantic v2, SQLAlchemy 2.x, Alembic, and Uvicorn.
- **Realtime**: Native FastAPI WebSockets (`/ws/kitchen`, `/ws/waiter`, `/ws/admin`, `/ws/customer`).
- **Database**: SQLite for local development (`sqlite:///./smartdine.db`), switchable to MySQL 8 for production via `DATABASE_URL` in `.env`.
- **Deployment**: Single FastAPI server (Uvicorn serving APIs, WebSockets, uploads, and static frontend).

---

## Project Structure

```text
smartdine/
├── .env                      # Local environment configuration
├── .gitignore                # Git ignore rules
├── PROJECT_SPEC.md           # Product and technical specifications
├── README.md                 # Setup and run instructions
├── run_smartdine.bat         # One-click Windows launcher (LAN + localhost)
├── docs/                     # Architecture & implementation plans
├── backend/                  # FastAPI backend
│   ├── app/
│   │   ├── api/              # REST & WebSocket routers
│   │   ├── core/             # Config, database, JWT security, QR tokens
│   │   ├── models/           # SQLAlchemy 2.x models
│   │   ├── schemas/          # Pydantic v2 schemas
│   │   ├── services/         # Business logic (WS manager, invoices, analytics, transitions)
│   │   └── main.py           # FastAPI entrypoint
│   ├── migrations/           # Alembic migrations
│   ├── scripts/              # Database seed script
│   ├── requirements.txt      # Python dependencies
│   └── tests/                # Pytest test suites
└── frontend/                 # Static web application
    ├── shared/               # Shared CSS, API fetch helper, auth, WebSocket client, utils
    ├── customer/             # QR entry, menu, cart, order tracking, receipt & review
    ├── kitchen/              # Kitchen display system
    ├── waiter/               # Waiter notification & table service portal
    ├── cashier/              # Cashier billing, dummy payment & tax invoices
    └── admin/                # Admin login, dashboard, menu, tables, analytics & reviews
```

---

## Windows Quickstart Instructions

Open **PowerShell** in `d:\smartdine`:

### 1. Create and Activate Python Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install Dependencies

```powershell
pip install -r backend\requirements.txt
```

### 3. Run Database Migrations and Seed Demo Data

```powershell
.\.venv\Scripts\alembic.exe -c backend\alembic.ini upgrade head
$env:PYTHONPATH = "backend"
python backend\scripts\seed_db.py
```

Demo staff accounts (password for all: `Password123!`):
- Owner: `owner@spicegarden.com`
- Manager: `manager@spicegarden.com`
- Chef: `chef@spicegarden.com`
- Waiter: `waiter@spicegarden.com`
- Cashier: `cashier@spicegarden.com`

### 4. Run Backend Tests

```powershell
.\.venv\Scripts\pytest.exe backend\tests -v
```

### 5. Start SmartDine AI

Run the batch launcher from `d:\smartdine`:

```bat
.\run_smartdine.bat
```

Or run Uvicorn directly:

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload
```

### Portal URLs
- **Staff Login**: `http://127.0.0.1:8000/admin/login.html`
- **Admin Dashboard**: `http://127.0.0.1:8000/admin/dashboard.html`
- **Menu Management**: `http://127.0.0.1:8000/admin/menu.html`
- **Tables & Printable QR Codes**: `http://127.0.0.1:8000/admin/tables.html`
- **Analytics Dashboard**: `http://127.0.0.1:8000/admin/analytics/index.html`
- **Reviews Management**: `http://127.0.0.1:8000/admin/reviews/index.html`
- **Kitchen Display**: `http://127.0.0.1:8000/kitchen/index.html`
- **Waiter Portal**: `http://127.0.0.1:8000/waiter/index.html`
- **Cashier & Billing**: `http://127.0.0.1:8000/cashier/index.html`
- **Tax Invoices**: `http://127.0.0.1:8000/cashier/invoices.html`
- **Customer Portal**: `http://127.0.0.1:8000/customer/`
- **Health Check**: `http://127.0.0.1:8000/health`
- **Swagger API Docs**: `http://127.0.0.1:8000/docs`
