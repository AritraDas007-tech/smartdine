from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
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
from app.api.ws import router as ws_router

app = FastAPI(
    title=settings.APP_NAME,
    description="Backend API for SmartDine AI - QR-based restaurant ordering system",
    version="1.0.0"
)

# Ensure uploads directory exists and mount for static file serving
uploads_path = Path(settings.UPLOAD_DIR)
uploads_path.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_path)), name="uploads")

# Configure CORS for frontend access
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(categories_router)
app.include_router(menu_items_router)
app.include_router(tables_router)
app.include_router(public_router)
app.include_router(public_sessions_router)
app.include_router(kitchen_router)
app.include_router(waiter_router)
app.include_router(ws_router)
