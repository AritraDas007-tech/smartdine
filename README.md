# SmartDine AI

QR-based restaurant ordering and management system. Customers scan a table-linked QR code to browse the menu, place orders, track kitchen preparation, and pay digitally.

---

## Tech Stack (Phase 1)

- **Frontend**: Plain HTML5, CSS3, vanilla JavaScript (ES6+). No frameworks, no build tools, no npm.
- **Backend**: Python FastAPI with Pydantic v2, SQLAlchemy, and Uvicorn.
- **Database**: SQLite for local development (`sqlite:///./smartdine.db`), switchable to MySQL 8 for production via `DATABASE_URL` in `.env`.
- **Deployment**: Single FastAPI server (Uvicorn serving both API/WebSockets and static frontend).

---

## Project Structure

```text
smartdine/
├── .env.example              # Environment variables template
├── .env                      # Local environment configuration
├── .gitignore                # Git ignore rules
├── PROJECT_SPEC.md           # Product and technical specifications
├── README.md                 # Setup and run instructions
├── docs/                     # Project documentation & plans
├── backend/                  # FastAPI backend
│   ├── app/
│   │   ├── api/              # API route controllers (/health)
│   │   ├── core/             # Configuration & database setup
│   │   ├── models/           # SQLAlchemy models (Phase 2)
│   │   ├── schemas/          # Pydantic schemas (Phase 2)
│   │   ├── services/         # Business services (Phase 2)
│   │   └── main.py           # FastAPI entrypoint with CORS
│   ├── requirements.txt      # Python dependencies
│   └── tests/                # Pytest unit tests
└── frontend/                 # Static web application
    ├── shared/               # Shared CSS, API fetch helper, utils
    ├── customer/             # Customer ordering interface
    ├── kitchen/              # Kitchen display system
    ├── waiter/               # Waiter notification dashboard
    └── admin/                # Admin & management panels
```

---

## Windows Quickstart Instructions

Open **PowerShell** in the project root directory (`d:\smartdine`):

### 1. Create and Activate Python Virtual Environment

```powershell
# Create virtual environment (.venv)
python -m venv .venv

# Activate virtual environment
.\.venv\Scripts\Activate.ps1
```

*(If PowerShell script execution is restricted, run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser` or use `.\.venv\Scripts\activate.bat` in CMD).*

### 2. Install Backend Dependencies

```powershell
pip install -r backend\requirements.txt
```

### 3. Setup Environment File

If `.env` does not already exist, copy it from `.env.example`:

```powershell
Copy-Item .env.example .env
```

### 4. Run Database Migrations and Seed Demo Data

Run Alembic migrations to create the database schema and execute the seed script:

```powershell
# Run Alembic migrations (creates all 13 core tables)
.\.venv\Scripts\alembic.exe -c backend\alembic.ini upgrade head

# Seed initial demo data (1 restaurant, 5 staff accounts, 5 tables, 3 categories, 10 menu items)
$env:PYTHONPATH = "backend"
python backend\scripts\seed_db.py
```

Demo staff accounts (password for all: `Password123!`):
- Owner: `owner@spicegarden.com`
- Manager: `manager@spicegarden.com`
- Chef: `chef@spicegarden.com`
- Waiter: `waiter@spicegarden.com`
- Cashier: `cashier@spicegarden.com`

### 5. Run Backend Tests

Verify that backend health checks, auth routes, JWT issuance, RBAC, and CORS work:

```powershell
$env:PYTHONPATH = "backend"
pytest backend\tests -v
```

### 6. Start SmartDine AI (Single Server)

Run the FastAPI application with Uvicorn (serves both the API/WebSockets and the static frontend):

```powershell
cd d:\smartdine\backend
..\.venv\Scripts\uvicorn.exe app.main:app --reload
```

Or from `d:\smartdine`:

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --reload
```

- **Root (redirects to Admin Login)**: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
- **Admin Login**: [http://127.0.0.1:8000/admin/login.html](http://127.0.0.1:8000/admin/login.html)
- **Admin Dashboard**: [http://127.0.0.1:8000/admin/dashboard.html](http://127.0.0.1:8000/admin/dashboard.html)
- **Menu Management**: [http://127.0.0.1:8000/admin/menu.html](http://127.0.0.1:8000/admin/menu.html)
- **Tables & Printable QR Codes**: [http://127.0.0.1:8000/admin/tables.html](http://127.0.0.1:8000/admin/tables.html)
- **Kitchen Display**: [http://127.0.0.1:8000/kitchen/index.html](http://127.0.0.1:8000/kitchen/index.html)
- **Waiter Portal**: [http://127.0.0.1:8000/waiter/index.html](http://127.0.0.1:8000/waiter/index.html)
- **Customer Portal**: [http://127.0.0.1:8000/customer/](http://127.0.0.1:8000/customer/)
- **Health Check**: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- **Interactive Swagger Docs**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **Uploaded Images**: `GET /uploads/{filename}`

Open [http://127.0.0.1:8000/customer/](http://127.0.0.1:8000/customer/) to check backend connectivity (the page fetches `/health` on the same origin and displays):
- **API Status**: `ok` (green badge)
- **Database**: `connected` (green badge)
- **Service Name**: `SmartDine AI`
- **Environment**: `development`
