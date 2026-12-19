from datetime import date
from decimal import Decimal
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel


class AnalyticsPeriod(str, Enum):
    today = "today"
    yesterday = "yesterday"
    last_7_days = "7d"
    last_30_days = "30d"
    monthly = "monthly"
    custom = "custom"


class ExportFormat(str, Enum):
    csv = "csv"
    json = "json"


class DashboardSummaryResponse(BaseModel):
    todays_revenue: Decimal
    todays_orders: int
    active_orders: int
    completed_orders: int
    cancelled_orders: int
    average_order_value: Decimal
    average_rating: Decimal = Decimal("0.00")
    total_reviews: int = 0
    skipped_reviews: int = 0
    review_rate: Decimal = Decimal("0.00")


class RevenuePoint(BaseModel):
    date: str
    revenue: Decimal
    orders: int


class RevenueAnalyticsResponse(BaseModel):
    period: AnalyticsPeriod
    start_date: date
    end_date: date
    total_revenue: Decimal
    order_count: int
    daily_breakdown: List[RevenuePoint]


class HourlyOrderPoint(BaseModel):
    hour: int
    count: int


class DailyOrderPoint(BaseModel):
    date: str
    count: int


class StatusOrderPoint(BaseModel):
    status: str
    count: int


class OrderAnalyticsResponse(BaseModel):
    start_date: date
    end_date: date
    by_hour: List[HourlyOrderPoint]
    by_day: List[DailyOrderPoint]
    by_status: List[StatusOrderPoint]


class MenuItemPerformance(BaseModel):
    menu_item_id: int
    item_name: str
    quantity_sold: int
    revenue: Decimal


class CategoryPerformance(BaseModel):
    category_id: int
    category_name: str
    quantity_sold: int
    revenue: Decimal


class MenuAnalyticsResponse(BaseModel):
    start_date: date
    end_date: date
    top_selling_items: List[MenuItemPerformance]
    least_selling_items: List[MenuItemPerformance]
    top_categories: List[CategoryPerformance]


class PaymentMethodBreakdown(BaseModel):
    method: str
    count: int
    total_amount: Decimal


class PaymentAnalyticsResponse(BaseModel):
    start_date: date
    end_date: date
    total_paid_amount: Decimal
    breakdown: List[PaymentMethodBreakdown]


class TableUtilizationItem(BaseModel):
    table_id: int
    table_number: str
    capacity: int
    session_count: int
    order_count: int
    revenue: Decimal


class TableAnalyticsResponse(BaseModel):
    start_date: date
    end_date: date
    total_tables: int
    active_tables: int
    occupied_tables: int
    utilization_percent: Decimal
    average_dining_minutes: Optional[Decimal] = None
    tables: List[TableUtilizationItem]
