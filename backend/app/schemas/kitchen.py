from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict

from app.models.order import OrderStatus


class KitchenOrderItemRead(BaseModel):
    """Line item details displayed on a kitchen order ticket."""
    id: int
    menu_item_id: int
    item_name: str
    quantity: int
    unit_price: Decimal
    subtotal: Decimal
    selected_modifiers: Optional[Any] = None

    model_config = ConfigDict(from_attributes=True)


class KitchenOrderRead(BaseModel):
    """Order ticket representation for the Kitchen Display System."""
    id: int
    restaurant_id: int
    table_session_id: int
    table_number: Optional[str] = None
    order_number: str
    status: OrderStatus
    special_notes: Optional[str] = None
    total_amount: Decimal
    created_at: datetime
    updated_at: datetime
    items: List[KitchenOrderItemRead]

    model_config = ConfigDict(from_attributes=True)
