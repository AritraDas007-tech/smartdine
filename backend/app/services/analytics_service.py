import csv
import io
import threading
import time
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.menu import Category, MenuItem
from app.models.order import Order, OrderItem, OrderStatus
from app.models.payment import Payment, PaymentMethod, PaymentStatus
from app.models.review import Review
from app.models.table import Table, TableSession, TableStatus
from app.schemas.analytics import (
    AnalyticsPeriod,
    CategoryPerformance,
    DailyOrderPoint,
    DashboardSummaryResponse,
    HourlyOrderPoint,
    MenuAnalyticsResponse,
    MenuItemPerformance,
    OrderAnalyticsResponse,
    PaymentAnalyticsResponse,
    PaymentMethodBreakdown,
    RevenueAnalyticsResponse,
    RevenuePoint,
    StatusOrderPoint,
    TableAnalyticsResponse,
    TableUtilizationItem,
)

CENT = Decimal("0.01")
CACHE_TTL_SECONDS = 30.0
ACTIVE_STATUSES = [
    OrderStatus.PLACED,
    OrderStatus.ACCEPTED,
    OrderStatus.PREPARING,
    OrderStatus.READY,
    OrderStatus.SERVED,
]
PAID_PAYMENT_STATUSES = [PaymentStatus.PAID, PaymentStatus.SUCCESSFUL]

_cache_lock = threading.Lock()
_analytics_cache: Dict[Tuple[Any, ...], Tuple[float, Any]] = {}


def clear_analytics_cache() -> None:
    """Clears the in-memory analytics TTL cache."""
    with _cache_lock:
        _analytics_cache.clear()


def _get_cached(key: Tuple[Any, ...]) -> Optional[Any]:
    now = time.monotonic()
    with _cache_lock:
        entry = _analytics_cache.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if now >= expires_at:
            del _analytics_cache[key]
            return None
        return value


def _set_cached(key: Tuple[Any, ...], value: Any) -> Any:
    with _cache_lock:
        _analytics_cache[key] = (time.monotonic() + CACHE_TTL_SECONDS, value)
    return value


def resolve_date_range(
    period: AnalyticsPeriod,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Tuple[date, date]:
    """Resolves a requested period or custom date pair into inclusive (start_date, end_date)."""
    today = datetime.now(timezone.utc).date()

    if period == AnalyticsPeriod.today:
        return today, today
    if period == AnalyticsPeriod.yesterday:
        y = today - timedelta(days=1)
        return y, y
    if period == AnalyticsPeriod.last_7_days:
        return today - timedelta(days=6), today
    if period == AnalyticsPeriod.last_30_days:
        return today - timedelta(days=29), today
    if period == AnalyticsPeriod.monthly:
        return today.replace(day=1), today

    # Custom range
    if start_date is None or end_date is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both start_date and end_date are required for custom period.",
        )
    if start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date cannot be after end_date.",
        )
    return start_date, end_date


def _dt_bounds(start_d: date, end_d: date) -> Tuple[datetime, datetime]:
    start_dt = datetime.combine(start_d, datetime.min.time(), tzinfo=timezone.utc)
    end_dt = datetime.combine(end_d + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    return start_dt, end_dt


def get_dashboard_summary(db: Session, restaurant_id: int) -> DashboardSummaryResponse:
    cache_key = ("dashboard", restaurant_id, datetime.now(timezone.utc).date().isoformat())
    cached = _get_cached(cache_key)
    if cached is not None:
        return cached

    today = datetime.now(timezone.utc).date()
    start_dt, end_dt = _dt_bounds(today, today)

    todays_orders = (
        db.query(func.count(Order.id))
        .filter(
            Order.restaurant_id == restaurant_id,
            Order.created_at >= start_dt,
            Order.created_at < end_dt,
        )
        .scalar()
        or 0
    )

    todays_revenue_raw = (
        db.query(func.coalesce(func.sum(Order.total_amount), 0))
        .filter(
            Order.restaurant_id == restaurant_id,
            Order.status != OrderStatus.CANCELLED,
            Order.created_at >= start_dt,
            Order.created_at < end_dt,
        )
        .scalar()
    )
    todays_revenue = Decimal(str(todays_revenue_raw or "0.00")).quantize(CENT, rounding=ROUND_HALF_UP)

    status_rows = (
        db.query(Order.status, func.count(Order.id))
        .filter(Order.restaurant_id == restaurant_id)
        .group_by(Order.status)
        .all()
    )
    status_counts = {st: cnt for st, cnt in status_rows}

    active_orders = sum(status_counts.get(st, 0) for st in ACTIVE_STATUSES)
    completed_orders = status_counts.get(OrderStatus.COMPLETED, 0)
    cancelled_orders = status_counts.get(OrderStatus.CANCELLED, 0)

    avg_raw = (
        db.query(func.coalesce(func.avg(Order.total_amount), 0))
        .filter(
            Order.restaurant_id == restaurant_id,
            Order.status != OrderStatus.CANCELLED,
        )
        .scalar()
    )
    aov = Decimal(str(avg_raw or "0.00")).quantize(CENT, rounding=ROUND_HALF_UP)

    review_rows = (
        db.query(Review.rating, Review.skipped)
        .filter(Review.restaurant_id == restaurant_id)
        .all()
    )
    total_reviews = sum(1 for r, s in review_rows if not s and r is not None)
    skipped_reviews = sum(1 for _, s in review_rows if s)
    rating_sum = sum(r for r, s in review_rows if not s and r is not None)
    avg_rating = (
        (Decimal(rating_sum) / Decimal(total_reviews)).quantize(CENT, rounding=ROUND_HALF_UP)
        if total_reviews > 0
        else Decimal("0.00")
    )
    total_feedback = total_reviews + skipped_reviews
    review_rate = (
        (Decimal(total_reviews) * Decimal("100") / Decimal(total_feedback)).quantize(CENT, rounding=ROUND_HALF_UP)
        if total_feedback > 0
        else Decimal("0.00")
    )

    result = DashboardSummaryResponse(
        todays_revenue=todays_revenue,
        todays_orders=todays_orders,
        active_orders=active_orders,
        completed_orders=completed_orders,
        cancelled_orders=cancelled_orders,
        average_order_value=aov,
        average_rating=avg_rating,
        total_reviews=total_reviews,
        skipped_reviews=skipped_reviews,
        review_rate=review_rate,
    )
    return _set_cached(cache_key, result)


def get_revenue_analytics(
    db: Session,
    restaurant_id: int,
    period: AnalyticsPeriod,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> RevenueAnalyticsResponse:
    start_d, end_d = resolve_date_range(period, start_date, end_date)
    cache_key = ("revenue", restaurant_id, period.value, start_d.isoformat(), end_d.isoformat())
    cached = _get_cached(cache_key)
    if cached is not None:
        return cached

    start_dt, end_dt = _dt_bounds(start_d, end_d)
    rows = (
        db.query(
            func.date(Order.created_at).label("day"),
            func.coalesce(func.sum(Order.total_amount), 0).label("rev"),
            func.count(Order.id).label("cnt"),
        )
        .filter(
            Order.restaurant_id == restaurant_id,
            Order.status != OrderStatus.CANCELLED,
            Order.created_at >= start_dt,
            Order.created_at < end_dt,
        )
        .group_by(func.date(Order.created_at))
        .order_by(func.date(Order.created_at).asc())
        .all()
    )

    by_day: Dict[str, RevenuePoint] = {}
    total_revenue = Decimal("0.00")
    total_orders = 0

    for day_val, rev_val, cnt_val in rows:
        day_str = str(day_val)
        rev = Decimal(str(rev_val or "0.00")).quantize(CENT, rounding=ROUND_HALF_UP)
        cnt = int(cnt_val or 0)
        by_day[day_str] = RevenuePoint(date=day_str, revenue=rev, orders=cnt)
        total_revenue += rev
        total_orders += cnt

    # Fill continuous dates for clean charts
    daily_breakdown: List[RevenuePoint] = []
    cur = start_d
    while cur <= end_d:
        ds = cur.isoformat()
        daily_breakdown.append(by_day.get(ds, RevenuePoint(date=ds, revenue=Decimal("0.00"), orders=0)))
        cur += timedelta(days=1)

    result = RevenueAnalyticsResponse(
        period=period,
        start_date=start_d,
        end_date=end_d,
        total_revenue=total_revenue.quantize(CENT, rounding=ROUND_HALF_UP),
        order_count=total_orders,
        daily_breakdown=daily_breakdown,
    )
    return _set_cached(cache_key, result)


def get_order_analytics(
    db: Session,
    restaurant_id: int,
    period: AnalyticsPeriod,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> OrderAnalyticsResponse:
    start_d, end_d = resolve_date_range(period, start_date, end_date)
    cache_key = ("orders", restaurant_id, period.value, start_d.isoformat(), end_d.isoformat())
    cached = _get_cached(cache_key)
    if cached is not None:
        return cached

    start_dt, end_dt = _dt_bounds(start_d, end_d)
    orders = (
        db.query(Order.created_at, Order.status)
        .filter(
            Order.restaurant_id == restaurant_id,
            Order.created_at >= start_dt,
            Order.created_at < end_dt,
        )
        .all()
    )

    hour_counts: Dict[int, int] = {h: 0 for h in range(24)}
    day_counts: Dict[str, int] = {}
    status_counts: Dict[str, int] = {}

    for created_at, st in orders:
        if created_at is not None:
            hour_counts[created_at.hour] = hour_counts.get(created_at.hour, 0) + 1
            ds = created_at.date().isoformat()
            day_counts[ds] = day_counts.get(ds, 0) + 1
        st_val = st.value if isinstance(st, OrderStatus) else str(st)
        status_counts[st_val] = status_counts.get(st_val, 0) + 1

    by_hour = [HourlyOrderPoint(hour=h, count=hour_counts[h]) for h in range(24)]
    by_day = [DailyOrderPoint(date=d, count=day_counts[d]) for d in sorted(day_counts.keys())]
    by_status = [StatusOrderPoint(status=s, count=c) for s, c in sorted(status_counts.items())]

    result = OrderAnalyticsResponse(
        start_date=start_d,
        end_date=end_d,
        by_hour=by_hour,
        by_day=by_day,
        by_status=by_status,
    )
    return _set_cached(cache_key, result)


def get_menu_analytics(
    db: Session,
    restaurant_id: int,
    period: AnalyticsPeriod,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    limit: int = 5,
) -> MenuAnalyticsResponse:
    start_d, end_d = resolve_date_range(period, start_date, end_date)
    cache_key = ("menu", restaurant_id, period.value, start_d.isoformat(), end_d.isoformat(), limit)
    cached = _get_cached(cache_key)
    if cached is not None:
        return cached

    start_dt, end_dt = _dt_bounds(start_d, end_d)

    item_rows = (
        db.query(
            OrderItem.menu_item_id,
            OrderItem.item_name,
            func.coalesce(func.sum(OrderItem.quantity), 0).label("qty"),
            func.coalesce(func.sum(OrderItem.subtotal), 0).label("rev"),
        )
        .join(Order, Order.id == OrderItem.order_id)
        .filter(
            Order.restaurant_id == restaurant_id,
            Order.status != OrderStatus.CANCELLED,
            Order.created_at >= start_dt,
            Order.created_at < end_dt,
        )
        .group_by(OrderItem.menu_item_id, OrderItem.item_name)
        .order_by(func.sum(OrderItem.quantity).desc())
        .all()
    )

    performances = [
        MenuItemPerformance(
            menu_item_id=mid,
            item_name=name,
            quantity_sold=int(qty or 0),
            revenue=Decimal(str(rev or "0.00")).quantize(CENT, rounding=ROUND_HALF_UP),
        )
        for mid, name, qty, rev in item_rows
    ]

    top_selling = performances[:limit]
    least_selling = sorted(performances, key=lambda x: (x.quantity_sold, x.revenue))[:limit]

    cat_rows = (
        db.query(
            Category.id,
            Category.name,
            func.coalesce(func.sum(OrderItem.quantity), 0).label("qty"),
            func.coalesce(func.sum(OrderItem.subtotal), 0).label("rev"),
        )
        .join(MenuItem, MenuItem.category_id == Category.id)
        .join(OrderItem, OrderItem.menu_item_id == MenuItem.id)
        .join(Order, Order.id == OrderItem.order_id)
        .filter(
            Order.restaurant_id == restaurant_id,
            Order.status != OrderStatus.CANCELLED,
            Order.created_at >= start_dt,
            Order.created_at < end_dt,
        )
        .group_by(Category.id, Category.name)
        .order_by(func.sum(OrderItem.quantity).desc())
        .limit(limit)
        .all()
    )

    top_categories = [
        CategoryPerformance(
            category_id=cid,
            category_name=cname,
            quantity_sold=int(qty or 0),
            revenue=Decimal(str(rev or "0.00")).quantize(CENT, rounding=ROUND_HALF_UP),
        )
        for cid, cname, qty, rev in cat_rows
    ]

    result = MenuAnalyticsResponse(
        start_date=start_d,
        end_date=end_d,
        top_selling_items=top_selling,
        least_selling_items=least_selling,
        top_categories=top_categories,
    )
    return _set_cached(cache_key, result)


def get_payment_analytics(
    db: Session,
    restaurant_id: int,
    period: AnalyticsPeriod,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> PaymentAnalyticsResponse:
    start_d, end_d = resolve_date_range(period, start_date, end_date)
    cache_key = ("payments", restaurant_id, period.value, start_d.isoformat(), end_d.isoformat())
    cached = _get_cached(cache_key)
    if cached is not None:
        return cached

    start_dt, end_dt = _dt_bounds(start_d, end_d)
    rows = (
        db.query(
            Payment.method,
            func.count(Payment.id),
            func.coalesce(func.sum(Payment.amount), 0),
        )
        .filter(
            Payment.restaurant_id == restaurant_id,
            Payment.status.in_(PAID_PAYMENT_STATUSES),
            Payment.created_at >= start_dt,
            Payment.created_at < end_dt,
        )
        .group_by(Payment.method)
        .all()
    )

    method_map: Dict[str, Tuple[int, Decimal]] = {}
    for method, cnt, amt in rows:
        m_key = method.value if isinstance(method, PaymentMethod) else str(method)
        method_map[m_key] = (
            int(cnt or 0),
            Decimal(str(amt or "0.00")).quantize(CENT, rounding=ROUND_HALF_UP),
        )

    breakdown: List[PaymentMethodBreakdown] = []
    total_paid = Decimal("0.00")
    for m_name in ("CASH", "CARD", "UPI"):
        cnt, amt = method_map.get(m_name, (0, Decimal("0.00")))
        breakdown.append(PaymentMethodBreakdown(method=m_name, count=cnt, total_amount=amt))
        total_paid += amt

    result = PaymentAnalyticsResponse(
        start_date=start_d,
        end_date=end_d,
        total_paid_amount=total_paid.quantize(CENT, rounding=ROUND_HALF_UP),
        breakdown=breakdown,
    )
    return _set_cached(cache_key, result)


def get_table_analytics(
    db: Session,
    restaurant_id: int,
    period: AnalyticsPeriod,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> TableAnalyticsResponse:
    start_d, end_d = resolve_date_range(period, start_date, end_date)
    cache_key = ("tables", restaurant_id, period.value, start_d.isoformat(), end_d.isoformat())
    cached = _get_cached(cache_key)
    if cached is not None:
        return cached

    start_dt, end_dt = _dt_bounds(start_d, end_d)

    tables = (
        db.query(Table)
        .filter(Table.restaurant_id == restaurant_id)
        .order_by(Table.table_number.asc())
        .all()
    )
    total_tables = len(tables)
    active_tables = sum(1 for t in tables if t.is_active)
    occupied_tables = sum(1 for t in tables if t.is_active and t.status == TableStatus.occupied)

    utilization_pct = (
        (Decimal(occupied_tables) * Decimal("100") / Decimal(active_tables)).quantize(CENT, rounding=ROUND_HALF_UP)
        if active_tables > 0
        else Decimal("0.00")
    )

    session_rows = (
        db.query(TableSession.table_id, func.count(TableSession.id))
        .filter(
            TableSession.restaurant_id == restaurant_id,
            TableSession.created_at >= start_dt,
            TableSession.created_at < end_dt,
        )
        .group_by(TableSession.table_id)
        .all()
    )
    session_counts = {tid: int(cnt or 0) for tid, cnt in session_rows}

    order_rows = (
        db.query(
            TableSession.table_id,
            func.count(Order.id),
            func.coalesce(func.sum(Order.total_amount), 0),
        )
        .join(TableSession, TableSession.id == Order.table_session_id)
        .filter(
            Order.restaurant_id == restaurant_id,
            Order.status != OrderStatus.CANCELLED,
            Order.created_at >= start_dt,
            Order.created_at < end_dt,
        )
        .group_by(TableSession.table_id)
        .all()
    )
    order_stats = {
        tid: (int(cnt or 0), Decimal(str(rev or "0.00")).quantize(CENT, rounding=ROUND_HALF_UP))
        for tid, cnt, rev in order_rows
    }

    # Average dining duration across completed/updated orders
    completed_orders = (
        db.query(Order.created_at, Order.updated_at)
        .filter(
            Order.restaurant_id == restaurant_id,
            Order.status == OrderStatus.COMPLETED,
            Order.created_at >= start_dt,
            Order.created_at < end_dt,
        )
        .all()
    )
    durations_min = [
        (upd - crt).total_seconds() / 60.0
        for crt, upd in completed_orders
        if crt is not None and upd is not None and upd >= crt
    ]
    avg_dining = (
        Decimal(str(sum(durations_min) / len(durations_min))).quantize(CENT, rounding=ROUND_HALF_UP)
        if durations_min
        else None
    )

    table_items = [
        TableUtilizationItem(
            table_id=t.id,
            table_number=t.table_number,
            capacity=t.capacity,
            session_count=session_counts.get(t.id, 0),
            order_count=order_stats.get(t.id, (0, Decimal("0.00")))[0],
            revenue=order_stats.get(t.id, (0, Decimal("0.00")))[1],
        )
        for t in tables
        if t.is_active
    ]

    result = TableAnalyticsResponse(
        start_date=start_d,
        end_date=end_d,
        total_tables=total_tables,
        active_tables=active_tables,
        occupied_tables=occupied_tables,
        utilization_percent=utilization_pct,
        average_dining_minutes=avg_dining,
        tables=table_items,
    )
    return _set_cached(cache_key, result)


def build_analytics_export_payload(
    db: Session,
    restaurant_id: int,
    period: AnalyticsPeriod,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> dict:
    """Aggregates all analytics sections for JSON or CSV export."""
    summary = get_dashboard_summary(db, restaurant_id)
    revenue = get_revenue_analytics(db, restaurant_id, period, start_date, end_date)
    orders = get_order_analytics(db, restaurant_id, period, start_date, end_date)
    menu = get_menu_analytics(db, restaurant_id, period, start_date, end_date)
    payments = get_payment_analytics(db, restaurant_id, period, start_date, end_date)
    tables = get_table_analytics(db, restaurant_id, period, start_date, end_date)

    return {
        "summary": summary.model_dump(mode="json"),
        "revenue": revenue.model_dump(mode="json"),
        "orders": orders.model_dump(mode="json"),
        "menu": menu.model_dump(mode="json"),
        "payments": payments.model_dump(mode="json"),
        "tables": tables.model_dump(mode="json"),
    }


def export_analytics_csv(export_data: dict) -> str:
    """Serializes daily revenue, payment breakdown, and top menu items into CSV."""
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(["Section", "Metric/Date", "Count/Qty", "Amount/Revenue"])
    for day_row in export_data["revenue"]["daily_breakdown"]:
        writer.writerow(["Daily Revenue", day_row["date"], day_row["orders"], day_row["revenue"]])
    for pay_row in export_data["payments"]["breakdown"]:
        writer.writerow(["Payments", pay_row["method"], pay_row["count"], pay_row["total_amount"]])
    for item_row in export_data["menu"]["top_selling_items"]:
        writer.writerow(["Top Items", item_row["item_name"], item_row["quantity_sold"], item_row["revenue"]])

    return output.getvalue()
