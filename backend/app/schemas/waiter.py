from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict

from app.models.order import OrderStatus
from app.models.table import TableStatus


class WaiterOrderItemRead(BaseModel):
    """Line item details displayed on the waiter portal."""
    id: int
    menu_item_id: int
    item_name: str
    quantity: int
    unit_price: Decimal
    subtotal: Decimal
    selected_modifiers: Optional[Any] = None

    model_config = ConfigDict(from_attributes=True)


class WaiterOrderRead(BaseModel):
    """Order representation for waiter service and billing views."""
    id: int
    restaurant_id: int
    table_session_id: int
    table_number: Optional[str] = None
    customer_name: Optional[str] = None
    order_number: str
    status: OrderStatus
    special_notes: Optional[str] = None
    subtotal: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    created_at: datetime
    updated_at: datetime
    items: List[WaiterOrderItemRead]

    model_config = ConfigDict(from_attributes=True)


class WaiterTableStatusUpdate(BaseModel):
    """Request schema to update a dining table's operational status."""
    status: TableStatus


class WaiterTableRead(BaseModel):
    """Dining table representation with active session metadata."""
    id: int
    restaurant_id: int
    table_number: str
    capacity: int
    status: TableStatus
    is_active: bool
    has_active_session: bool
    active_session_id: Optional[int] = None
    customer_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BillRequestResponse(BaseModel):
    """Response returned when a waiter requests a bill for a served order."""
    order_id: int
    order_number: str
    table_number: Optional[str] = None
    total_amount: Decimal
    status: OrderStatus
    message: str
    requested_at: datetime
