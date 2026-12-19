from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


# --- Sessions -----------------------------------------------------------------

class SessionCreate(BaseModel):
    qr_token: str = Field(..., min_length=1, max_length=2048, description="Signed QR token from the table QR code")


class SessionResponse(BaseModel):
    session_token: str
    restaurant_name: str
    table_number: str
    expires_at: datetime


# --- Menu ---------------------------------------------------------------------

class CategoryResponse(BaseModel):
    id: int
    name: str
    display_order: int


class ModifierOptionResponse(BaseModel):
    id: int
    name: str
    price: str


class ModifierGroupResponse(BaseModel):
    name: str
    options: List[ModifierOptionResponse]


class MenuItemResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    price: str
    gst_rate: str
    veg: bool
    category_id: int
    image_url: Optional[str]
    modifiers: List[ModifierGroupResponse]


class MenuResponse(BaseModel):
    categories: List[CategoryResponse]
    items: List[MenuItemResponse]


# --- Orders -------------------------------------------------------------------

class OrderItemModifier(BaseModel):
    modifier_id: int


class OrderItemCreate(BaseModel):
    menu_item_id: int
    quantity: int = Field(..., ge=1, le=20)
    modifiers: List[OrderItemModifier] = Field(default_factory=list)


class OrderCreate(BaseModel):
    items: List[OrderItemCreate] = Field(..., min_length=1)
    special_notes: Optional[str] = Field(None, max_length=500)


class OrderResponse(BaseModel):
    order_id: int
    order_number: Optional[str] = None
    status: str
    total: str
    created_at: datetime


class OrderDetailItem(BaseModel):
    menu_item_id: int
    item_name: str
    quantity: int
    unit_price: str
    subtotal: str
    selected_modifiers: List[Dict] = Field(default_factory=list)


class OrderDetailResponse(OrderResponse):
    items: List[OrderDetailItem]
    payment_method: Optional[str] = None
    payment_status: Optional[str] = None
    paid_at: Optional[datetime] = None
    invoice_number: Optional[str] = None
