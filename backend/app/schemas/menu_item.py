from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict


# Modifier Schemas
class ModifierBase(BaseModel):
    group_name: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=80)
    price_delta: Decimal = Field(default=Decimal("0.00"), ge=0)
    is_available: bool = True
    is_active: bool = True


class ModifierCreate(ModifierBase):
    pass


class ModifierUpdate(BaseModel):
    group_name: Optional[str] = Field(None, min_length=1, max_length=50)
    name: Optional[str] = Field(None, min_length=1, max_length=80)
    price_delta: Optional[Decimal] = Field(None, ge=0)
    is_available: Optional[bool] = None
    is_active: Optional[bool] = None


class ModifierRead(ModifierBase):
    id: int
    restaurant_id: int
    menu_item_id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Menu Item Schemas
class MenuItemBase(BaseModel):
    category_id: int
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None
    price: Decimal = Field(..., ge=0)
    is_veg: bool = True
    is_available: bool = True
    is_active: bool = True
    image_url: Optional[str] = None
    preparation_time_minutes: int = Field(default=15, ge=1, le=180)
    gst_rate: Decimal = Field(default=Decimal("5.00"), ge=0, le=100)


class MenuItemCreate(MenuItemBase):
    pass


class MenuItemUpdate(BaseModel):
    category_id: Optional[int] = None
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    description: Optional[str] = None
    price: Optional[Decimal] = Field(None, ge=0)
    is_veg: Optional[bool] = None
    is_available: Optional[bool] = None
    is_active: Optional[bool] = None
    image_url: Optional[str] = None
    preparation_time_minutes: Optional[int] = Field(None, ge=1, le=180)
    gst_rate: Optional[Decimal] = Field(None, ge=0, le=100)


class AvailabilityToggleRequest(BaseModel):
    is_available: bool


class MenuItemRead(MenuItemBase):
    id: int
    restaurant_id: int
    created_at: datetime
    updated_at: datetime
    modifiers: List[ModifierRead] = []

    model_config = ConfigDict(from_attributes=True)
