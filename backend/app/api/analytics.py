import json
import logging
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_roles
from app.models.user import User, UserRole
from app.schemas.analytics import (
    AnalyticsPeriod,
    DashboardSummaryResponse,
    ExportFormat,
    MenuAnalyticsResponse,
    OrderAnalyticsResponse,
    PaymentAnalyticsResponse,
    RevenueAnalyticsResponse,
    TableAnalyticsResponse,
)
from app.services import analytics_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/analytics", tags=["Analytics"])

ANALYTICS_ROLES = [UserRole.owner, UserRole.manager]


@router.get("/dashboard", response_model=DashboardSummaryResponse)
def analytics_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ANALYTICS_ROLES)),
) -> DashboardSummaryResponse:
    """Returns high-level KPI metrics for the restaurant."""
    return analytics_service.get_dashboard_summary(db, current_user.restaurant_id)


@router.get("/revenue", response_model=RevenueAnalyticsResponse)
def analytics_revenue(
    period: AnalyticsPeriod = Query(AnalyticsPeriod.last_7_days),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ANALYTICS_ROLES)),
) -> RevenueAnalyticsResponse:
    """Returns daily revenue breakdown for the selected period or custom date range."""
    return analytics_service.get_revenue_analytics(
        db=db,
        restaurant_id=current_user.restaurant_id,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/orders", response_model=OrderAnalyticsResponse)
def analytics_orders(
    period: AnalyticsPeriod = Query(AnalyticsPeriod.last_7_days),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ANALYTICS_ROLES)),
) -> OrderAnalyticsResponse:
    """Returns order counts grouped by hour, day, and status."""
    return analytics_service.get_order_analytics(
        db=db,
        restaurant_id=current_user.restaurant_id,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/menu", response_model=MenuAnalyticsResponse)
def analytics_menu(
    period: AnalyticsPeriod = Query(AnalyticsPeriod.last_7_days),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    limit: int = Query(5, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ANALYTICS_ROLES)),
) -> MenuAnalyticsResponse:
    """Returns top selling items, least selling items, and top categories."""
    return analytics_service.get_menu_analytics(
        db=db,
        restaurant_id=current_user.restaurant_id,
        period=period,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@router.get("/payments", response_model=PaymentAnalyticsResponse)
def analytics_payments(
    period: AnalyticsPeriod = Query(AnalyticsPeriod.last_7_days),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ANALYTICS_ROLES)),
) -> PaymentAnalyticsResponse:
    """Returns payment method distribution (Cash, Card, UPI)."""
    return analytics_service.get_payment_analytics(
        db=db,
        restaurant_id=current_user.restaurant_id,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/tables", response_model=TableAnalyticsResponse)
def analytics_tables(
    period: AnalyticsPeriod = Query(AnalyticsPeriod.last_7_days),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ANALYTICS_ROLES)),
) -> TableAnalyticsResponse:
    """Returns table utilization and average dining duration."""
    return analytics_service.get_table_analytics(
        db=db,
        restaurant_id=current_user.restaurant_id,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/export")
def analytics_export(
    format: ExportFormat = Query(ExportFormat.csv),
    period: AnalyticsPeriod = Query(AnalyticsPeriod.last_7_days),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ANALYTICS_ROLES)),
) -> Response:
    """Exports analytics report in CSV or JSON format."""
    payload = analytics_service.build_analytics_export_payload(
        db=db,
        restaurant_id=current_user.restaurant_id,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )

    logger.info(
        "Analytics exported (%s, period=%s) by user %s (restaurant_id=%s)",
        format.value,
        period.value,
        current_user.id,
        current_user.restaurant_id,
    )

    if format == ExportFormat.json:
        return Response(
            content=json.dumps(payload, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="analytics_{period.value}.json"'},
        )

    csv_content = analytics_service.export_analytics_csv(payload)
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="analytics_{period.value}.csv"'},
    )
