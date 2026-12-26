import re
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.user import UserRole

NAME_PATTERN = re.compile(r"^[A-Za-z ]+$")
PHONE_PATTERN = re.compile(r"^\d{10}$")


def _validate_employee_name(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Employee name is required")
    cleaned = " ".join(value.strip().split())
    if len(cleaned) < 3 or len(cleaned) > 100:
        raise ValueError("Employee name must be between 3 and 100 characters")
    if not NAME_PATTERN.match(cleaned):
        raise ValueError("Employee name may contain letters and spaces only")
    return cleaned


def _validate_phone(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Phone number is required")
    cleaned = value.strip()
    if not PHONE_PATTERN.match(cleaned):
        raise ValueError("Phone number must be exactly 10 numeric digits")
    return cleaned


def _normalize_staff_role(value: Any) -> UserRole:
    """Accepts 'kitchen' as an alias for UserRole.chef alongside standard UserRole values."""
    if isinstance(value, UserRole):
        return value
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned == "kitchen":
            return UserRole.chef
        return UserRole(cleaned)
    raise ValueError("Invalid staff role")


class StaffCreate(BaseModel):
    full_name: str = Field(..., min_length=3, max_length=100)
    email: EmailStr
    phone: str = Field(..., min_length=10, max_length=10)
    role: UserRole
    password: str = Field(..., min_length=6, max_length=100)
    employee_code: Optional[str] = Field(None, max_length=32)
    join_date: Optional[date] = None
    is_active: bool = True
    shift_id: Optional[int] = None

    @field_validator("full_name", mode="before")
    @classmethod
    def validate_full_name(cls, v: Any) -> str:
        return _validate_employee_name(v)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: Any) -> Any:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, v: Any) -> str:
        return _validate_phone(v)

    @field_validator("role", mode="before")
    @classmethod
    def validate_role(cls, v: Any) -> UserRole:
        return _normalize_staff_role(v)


class StaffUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=3, max_length=100)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, min_length=10, max_length=10)
    role: Optional[UserRole] = None
    password: Optional[str] = Field(None, min_length=6, max_length=100)
    employee_code: Optional[str] = Field(None, max_length=32)
    join_date: Optional[date] = None
    is_active: Optional[bool] = None
    shift_id: Optional[int] = None

    @field_validator("full_name", mode="before")
    @classmethod
    def validate_full_name(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _validate_employee_name(v)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: Any) -> Any:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _validate_phone(v)

    @field_validator("role", mode="before")
    @classmethod
    def validate_role(cls, v: Any) -> Optional[UserRole]:
        if v is None:
            return None
        return _normalize_staff_role(v)


class StaffRead(BaseModel):
    id: int
    restaurant_id: int
    employee_id: str
    full_name: str
    email: str
    phone: Optional[str] = None
    role: UserRole
    is_active: bool
    join_date: Optional[date] = None
    last_login: Optional[datetime] = None
    shift_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AttendanceActionRequest(BaseModel):
    user_id: Optional[int] = None


class AttendanceRead(BaseModel):
    id: int
    restaurant_id: int
    user_id: int
    employee_id: str
    employee_name: str
    role: UserRole
    check_in: datetime
    check_out: Optional[datetime] = None
    working_hours: Optional[Decimal] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ShiftEmployeeSummary(BaseModel):
    id: int
    employee_id: str
    full_name: str
    role: UserRole


class ShiftCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    start_time: time
    end_time: time
    assigned_employee_ids: List[int] = Field(default_factory=list)
    is_active: bool = True


class ShiftUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=80)
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    assigned_employee_ids: Optional[List[int]] = None
    is_active: Optional[bool] = None


class ShiftRead(BaseModel):
    id: int
    restaurant_id: int
    name: str
    start_time: time
    end_time: time
    is_active: bool
    assigned_employees: List[ShiftEmployeeSummary] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
