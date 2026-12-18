from fastapi import APIRouter
from app.core.config import settings
from app.core.database import check_db_connection

router = APIRouter(tags=["Health"])


@router.get("/health")
def get_health():
    """Health check endpoint to verify backend API and database connectivity."""
    db_connected = check_db_connection()
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database": "connected" if db_connected else "unavailable"
    }
