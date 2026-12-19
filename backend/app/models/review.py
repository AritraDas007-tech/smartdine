from typing import Optional
from sqlalchemy import Text, Integer, Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin


class Review(Base, TimestampMixin):
    """Customer ratings and feedback."""
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=True, index=True)
    table_session_id: Mapped[Optional[int]] = mapped_column(ForeignKey("table_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    rating: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    skipped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    order: Mapped[Optional["Order"]] = relationship("Order", back_populates="reviews")

    __table_args__ = (
        UniqueConstraint("order_id", name="uq_reviews_order_id"),
    )
