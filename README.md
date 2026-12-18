# SmartDine AI

QR-based restaurant ordering and management system. Customers scan a table-linked QR code to browse the menu, place orders, track kitchen preparation, and pay digitally.

---

## Tech Stack (Phase 1)

- **Frontend**: Plain HTML5, CSS3, vanilla JavaScript (ES6+). No frameworks, no build tools, no npm.
- **Backend**: Python FastAPI with Pydantic v2, SQLAlchemy, and Uvicorn.
- **Database**: SQLite for local development (`sqlite:///./smartdine.db`), switchable to MySQL 8 for production via `DATABASE_URL` in `.env`.
- **Static Server**: Python built-in `http.server`.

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

### 6. Start Backend API Server

Run the FastAPI application with Uvicorn on port **8000**:

```powershell
python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

- API Base URL: [http://127.0.0.1:8000](http://127.0.0.1:8000)
- Health Check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- Interactive Swagger Docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- Auth Endpoints: `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me`
- Categories Endpoints: `GET/POST /admin/categories`, `GET/PUT/DELETE /admin/categories/{id}`
- Menu Items Endpoints: `GET/POST /admin/menu-items`, `GET/PUT/DELETE /admin/menu-items/{id}`, `PATCH /admin/menu-items/{id}/availability`, `POST /admin/menu-items/{id}/image`
- Modifiers Endpoints: `GET/POST /admin/menu-items/{id}/modifiers`, `PUT/DELETE /admin/modifiers/{id}`
- Tables & QR Endpoints: `GET/POST /admin/tables`, `GET/PUT/DELETE /admin/tables/{id}`, `GET /admin/tables/{id}/qr`, `POST /admin/tables/{id}/regenerate-qr`
- Public Resolver: `GET /public/resolve-table?t=<signed_token>`
- Uploaded Images: `GET /uploads/{filename}`

### 7. Start Frontend Server

Open a **second PowerShell window**, navigate to `d:\smartdine`, and run:

```powershell
python -m http.server 8080 --directory frontend
```

### 8. View Admin & Customer Pages

- **Admin Login**: [http://localhost:8080/admin/login.html](http://localhost:8080/admin/login.html)
- **Admin Dashboard**: [http://localhost:8080/admin/dashboard.html](http://localhost:8080/admin/dashboard.html)
- **Menu Management**: [http://localhost:8080/admin/menu.html](http://localhost:8080/admin/menu.html)
- **Tables & Printable QR Codes**: [http://localhost:8080/admin/tables.html](http://localhost:8080/admin/tables.html)
- **Customer Health Page**: [http://localhost:8080/customer/index.html](http://localhost:8080/customer/index.html)

Open your browser and navigate to:
[http://localhost:8080/customer/index.html](http://localhost:8080/customer/index.html)

The page will immediately fetch `/health` from the backend at `http://127.0.0.1:8000/health` and display:
- **API Status**: `ok` (green badge)
- **Database**: `connected` (green badge)
- **Service Name**: `SmartDine AI`
- **Environment**: `development`
