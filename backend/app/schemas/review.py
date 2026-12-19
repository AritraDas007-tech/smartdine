from datetime import datetime
from decimal import Decimal
from typing import Dict, Optional
from pydantic import BaseModel, ConfigDict, Field


class ReviewCreate(BaseModel):
    """Customer request to submit a 1-5 star review for a completed order."""
    order_id: int
    rating: int = Field(..., ge=1, le=5)
    comment: Optional[str] = Field(None, max_length=500)


class ReviewSkipRequest(BaseModel):
    """Customer request to skip reviewing a completed order."""
    order_id: int


class ReviewRead(BaseModel):
    """Review response schema."""
    id: int
    restaurant_id: int
    restaurant_name: Optional[str] = None
    order_id: Optional[int] = None
    order_number: Optional[str] = None
    table_session_id: Optional[int] = None
    table_number: Optional[str] = None
    customer_name: Optional[str] = None
    rating: Optional[int] = None
    comment: Optional[str] = None
    skipped: bool
    is_public: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReviewSummaryResponse(BaseModel):
    """Aggregated review metrics for admin dashboard and analytics."""
    average_rating: Decimal
    total_reviews: int
    total_skipped: int
    review_rate: Decimal
    rating_distribution: Dict[int, int]
