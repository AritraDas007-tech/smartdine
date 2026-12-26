import enum
from datetime import date, datetime
from typing import Optional
from sqlalchemy import String, Boolean, Date, DateTime, Enum, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin


class UserRole(str, enum.Enum):
    owner = "owner"
    manager = "manager"
    chef = "chef"
    waiter = "waiter"
    cashier = "cashier"


class User(Base, TimestampMixin):
    """Staff and administrative users with role-based access control."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole, native_enum=False), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    employee_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    join_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    last_login: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    restaurant: Mapped["Restaurant"] = relationship("Restaurant", back_populates="users")

    __table_args__ = (
        UniqueConstraint("restaurant_id", "email", name="uq_users_restaurant_email"),
    )
