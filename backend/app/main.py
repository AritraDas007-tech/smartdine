import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import (
    settings,
    check_configured_base_url_ip,
    detect_lan_ip,
    get_app_base_url,
    resolve_app_base_url,
)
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
from app.api.staff import attendance_router, shifts_router, staff_router
from app.api.ws import router as ws_router

logger = logging.getLogger(__name__)
LAST_BASE_URL_FILE = Path(__file__).resolve().parents[1] / ".last_base_url"


def sync_base_url_state(state_file: Path, current_base_url: str) -> bool:
    """
    Compares `current_base_url` with the last recorded value in `state_file`
    for startup logging only (QR generation does not depend on this file).
    Returns True if the base URL changed (or state file was missing), False otherwise.
    """
    previous = state_file.read_text(encoding="utf-8").strip() if state_file.exists() else None
    if previous == current_base_url:
        logger.info("BASE_URL unchanged since last startup: %s", current_base_url)
        return False

    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(current_base_url, encoding="utf-8")
    if previous is None:
        logger.info("Recorded initial BASE_URL: %s", current_base_url)
    else:
        logger.info("BASE_URL changed from %s to %s", previous, current_base_url)
    return True


@asynccontextmanager
async def lifespan(_app: FastAPI):
    lan_ip = detect_lan_ip() or "unavailable"
    base_url, source = resolve_app_base_url()
    logger.info("Current LAN IP: %s", lan_ip)
    logger.info("Current Base URL: %s (source: %s)", base_url, source)

    stale_warning = check_configured_base_url_ip(base_url)
    if stale_warning:
        logger.warning(stale_warning)

    sync_base_url_state(LAST_BASE_URL_FILE, base_url)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description="Backend API and web server for SmartDine AI - QR-based restaurant ordering system",
    version="1.0.0",
    lifespan=lifespan,
)

# Configure CORS using resolved base URL and dynamic dev LAN origins
cors_origins = [get_app_base_url()]

cors_origin_regex = (
    r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?$"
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
app.include_router(staff_router)
app.include_router(attendance_router)
app.include_router(shifts_router)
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
