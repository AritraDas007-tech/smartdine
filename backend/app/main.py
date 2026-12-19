from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.api.health import router as health_router
from app.api.auth import router as auth_router
from app.api.categories import router as categories_router
from app.api.menu_items import router as menu_items_router
from app.api.tables import router as tables_router
from app.api.public import router as public_router
from app.api.public_sessions import router as public_sessions_router
from app.api.kitchen import router as kitchen_router
from app.api.waiter import router as waiter_router
from app.api.cashier import router as cashier_router
from app.api.invoices import router as invoices_router
from app.api.analytics import router as analytics_router
from app.api.reviews import router as reviews_router
from app.api.ws import router as ws_router

app = FastAPI(
    title=settings.APP_NAME,
    description="Backend API and web server for SmartDine AI - QR-based restaurant ordering system",
    version="1.0.0"
)

# Configure CORS
cors_origins = list(
    getattr(settings, "CORS_ORIGINS", ["http://localhost:8080", "http://127.0.0.1:8080", "http://localhost:8000", "http://127.0.0.1:8000"])
)
frontend_origin = settings.FRONTEND_BASE_URL.strip().rstrip("/")
if frontend_origin and frontend_origin not in cors_origins:
    cors_origins.append(frontend_origin)

cors_origin_regex = (
    r"^http://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$"
    if settings.APP_ENV == "development"
    else None
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_origin_regex=cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API & WebSocket routers first so they take precedence over static files
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(categories_router)
app.include_router(menu_items_router)
app.include_router(tables_router)
app.include_router(public_router)
app.include_router(public_sessions_router)
app.include_router(kitchen_router)
app.include_router(waiter_router)
app.include_router(cashier_router)
app.include_router(invoices_router)
app.include_router(analytics_router)
app.include_router(reviews_router)
app.include_router(ws_router)


@app.get("/", include_in_schema=False)
def root_redirect() -> RedirectResponse:
    """Redirects the root URL to the staff/admin login page."""
    return RedirectResponse(url="/admin/login.html", status_code=302)


# Ensure uploads directory exists and mount for uploaded menu images
uploads_path = Path(settings.UPLOAD_DIR)
uploads_path.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_path)), name="uploads")

# Serve the static frontend on the same FastAPI server
frontend_path = Path(__file__).resolve().parents[2] / "frontend"
if frontend_path.exists():
    app.mount("/", StaticFiles(directory=str(frontend_path), html=True), name="frontend")
