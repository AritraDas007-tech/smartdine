from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict
from app.models.table import TableStatus


class TableBase(BaseModel):
    table_number: str = Field(..., min_length=1, max_length=20)
    capacity: int = Field(default=4, ge=1, le=50)
    is_active: bool = True


class TableCreate(TableBase):
    pass


class TableUpdate(BaseModel):
    table_number: Optional[str] = Field(None, min_length=1, max_length=20)
    capacity: Optional[int] = Field(None, ge=1, le=50)
    status: Optional[TableStatus] = None
    is_active: Optional[bool] = None


class TableRead(TableBase):
    id: int
    restaurant_id: int
    status: TableStatus
    qr_code_token: str
    qr_token: str
    qr_customer_url: str
    qr_download_url: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TableResolveResponse(BaseModel):
    is_valid: bool
    restaurant_id: int
    restaurant_name: str
    table_id: int
    table_number: str
    capacity: int
