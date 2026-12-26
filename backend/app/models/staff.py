from datetime import datetime, time
from decimal import Decimal
from typing import List, Optional
from sqlalchemy import String, Boolean, Time, Numeric, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin


class Attendance(Base, TimestampMixin):
    """Staff check-in, check-out, and computed working hours."""
    __tablename__ = "attendance_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    check_in: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    check_out: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    working_hours: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), nullable=True)

    # Relationships
    user: Mapped["User"] = relationship("User")


class Shift(Base, TimestampMixin):
    """Work shift schedule for a restaurant."""
    __tablename__ = "shifts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    assignments: Mapped[List["ShiftAssignment"]] = relationship(
        "ShiftAssignment",
        back_populates="shift",
        cascade="all, delete-orphan",
    )


class ShiftAssignment(Base, TimestampMixin):
    """Associates staff users with a shift."""
    __tablename__ = "shift_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    # Relationships
    shift: Mapped["Shift"] = relationship("Shift", back_populates="assignments")
    user: Mapped["User"] = relationship("User")

    __table_args__ = (
        UniqueConstraint("shift_id", "user_id", name="uq_shift_assignments_shift_user"),
    )
