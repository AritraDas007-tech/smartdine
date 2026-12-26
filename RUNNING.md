# Running SmartDine AI

SmartDine AI runs as a **single FastAPI server** that serves both the backend API/WebSockets and the static frontend.

## Start the Server

From `d:\smartdine\backend`:

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Or from the project root (`d:\smartdine`):

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload
```

## Access URLs

- **Root (redirects to login):** `http://127.0.0.1:8000/`
- **Admin / Staff Login:** `http://127.0.0.1:8000/admin/login.html`
- **Kitchen Display:** `http://127.0.0.1:8000/kitchen/index.html`
- **Waiter Portal:** `http://127.0.0.1:8000/waiter/index.html`
- **Customer QR Entry:** `http://127.0.0.1:8000/customer/?t=<table_token>`
- **API Docs (Swagger):** `http://127.0.0.1:8000/docs`
