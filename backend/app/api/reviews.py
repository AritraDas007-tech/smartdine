import logging
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db, get_public_user, require_roles
from app.models.order import Order, OrderStatus
from app.models.review import Review
from app.models.table import TableSession
from app.models.user import User, UserRole
from app.schemas.review import ReviewCreate, ReviewRead, ReviewSkipRequest, ReviewSummaryResponse
from app.services.analytics_service import clear_analytics_cache

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/reviews", tags=["Reviews & Feedback"])

ADMIN_REVIEW_ROLES = [UserRole.owner, UserRole.manager]
CENT = Decimal("0.01")


def _review_query(db: Session, restaurant_id: int):
    """Base tenant-scoped Review query with eager-loaded order, restaurant, and table."""
    return (
        db.query(Review)
        .options(
            joinedload(Review.order).joinedload(Order.restaurant),
            joinedload(Review.order).joinedload(Order.table_session).joinedload(TableSession.table),
        )
        .filter(Review.restaurant_id == restaurant_id)
    )


def _to_review_read(review: Review) -> ReviewRead:
    order = review.order
    table_number = (
        order.table_session.table.table_number
        if order and order.table_session and order.table_session.table
        else None
    )
    customer_name = (
        order.table_session.customer_name
        if order and order.table_session
        else None
    )
    return ReviewRead(
        id=review.id,
        restaurant_id=review.restaurant_id,
        restaurant_name=order.restaurant.name if order and order.restaurant else None,
        order_id=review.order_id,
        order_number=order.order_number if order else None,
        table_session_id=review.table_session_id,
        table_number=table_number,
        customer_name=customer_name,
        rating=review.rating,
        comment=review.comment,
        skipped=review.skipped,
        is_public=review.is_public,
        created_at=review.created_at,
    )


def _validate_customer_review_order(db: Session, current: dict, order_id: int) -> Order:
    """Validates that the order belongs to the customer's session, is COMPLETED, and has no review yet."""
    order = (
        db.query(Order)
        .options(
            joinedload(Order.restaurant),
            joinedload(Order.table_session).joinedload(TableSession.table),
        )
        .filter(
            Order.id == order_id,
            Order.table_session_id == current["session_id"],
            Order.restaurant_id == current["restaurant_id"],
        )
        .first()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    if order.status != OrderStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only COMPLETED orders can be reviewed (current status: '{order.status.value}').",
        )

    existing = db.query(Review).filter(Review.order_id == order.id).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Feedback has already been recorded for this order.",
        )

    return order


@router.post("", response_model=ReviewRead, status_code=status.HTTP_201_CREATED)
def submit_review(
    payload: ReviewCreate,
    current: dict = Depends(get_public_user),
    db: Session = Depends(get_db),
) -> ReviewRead:
    """Submits an optional customer rating (1-5) and comment for a completed order."""
    order = _validate_customer_review_order(db, current, payload.order_id)
    cleaned_comment = payload.comment.strip() if payload.comment else None

    review = Review(
        restaurant_id=order.restaurant_id,
        order_id=order.id,
        table_session_id=current["session_id"],
        rating=payload.rating,
        comment=cleaned_comment or None,
        skipped=False,
        is_public=True,
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    clear_analytics_cache()

    logger.info(
        "Review submitted (id=%s, rating=%s) for order %s (restaurant_id=%s)",
        review.id,
        review.rating,
        order.order_number,
        order.restaurant_id,
    )
    loaded = _review_query(db, order.restaurant_id).filter(Review.id == review.id).first()
    return _to_review_read(loaded)


@router.post("/skip", response_model=ReviewRead, status_code=status.HTTP_201_CREATED)
def skip_review(
    payload: ReviewSkipRequest,
    current: dict = Depends(get_public_user),
    db: Session = Depends(get_db),
) -> ReviewRead:
    """Marks a completed order's review as skipped (skipped=True)."""
    order = _validate_customer_review_order(db, current, payload.order_id)

    review = Review(
        restaurant_id=order.restaurant_id,
        order_id=order.id,
        table_session_id=current["session_id"],
        rating=None,
        comment=None,
        skipped=True,
        is_public=False,
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    clear_analytics_cache()

    logger.info(
        "Review skipped (id=%s) for order %s (restaurant_id=%s)",
        review.id,
        order.order_number,
        order.restaurant_id,
    )
    loaded = _review_query(db, order.restaurant_id).filter(Review.id == review.id).first()
    return _to_review_read(loaded)


@router.get("/summary", response_model=ReviewSummaryResponse)
def get_reviews_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ADMIN_REVIEW_ROLES)),
) -> ReviewSummaryResponse:
    """Returns average rating, total submitted/skipped counts, review rate, and 1-5 distribution."""
    reviews = (
        db.query(Review.rating, Review.skipped)
        .filter(Review.restaurant_id == current_user.restaurant_id)
        .all()
    )

    dist: Dict[int, int] = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    total_reviews = 0
    total_skipped = 0
    rating_sum = 0

    for rating, skipped in reviews:
        if skipped:
            total_skipped += 1
        elif rating is not None:
            total_reviews += 1
            rating_sum += rating
            if rating in dist:
                dist[rating] += 1

    avg_rating = (
        (Decimal(rating_sum) / Decimal(total_reviews)).quantize(CENT, rounding=ROUND_HALF_UP)
        if total_reviews > 0
        else Decimal("0.00")
    )
    total_feedback = total_reviews + total_skipped
    review_rate = (
        (Decimal(total_reviews) * Decimal("100") / Decimal(total_feedback)).quantize(CENT, rounding=ROUND_HALF_UP)
        if total_feedback > 0
        else Decimal("0.00")
    )

    return ReviewSummaryResponse(
        average_rating=avg_rating,
        total_reviews=total_reviews,
        total_skipped=total_skipped,
        review_rate=review_rate,
        rating_distribution=dist,
    )


@router.get("", response_model=List[ReviewRead])
def list_reviews(
    rating: Optional[int] = Query(None, ge=1, le=5),
    skipped: Optional[bool] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    restaurant_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ADMIN_REVIEW_ROLES)),
) -> List[ReviewRead]:
    """Lists reviews for the authenticated owner/manager's restaurant with optional filters."""
    if restaurant_id is not None and restaurant_id != current_user.restaurant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access to another restaurant's reviews is forbidden",
        )

    query = _review_query(db, current_user.restaurant_id)
    if rating is not None:
        query = query.filter(Review.rating == rating)
    if skipped is not None:
        query = query.filter(Review.skipped == skipped)
    if start_date is not None:
        start_dt = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc)
        query = query.filter(Review.created_at >= start_dt)
    if end_date is not None:
        end_dt = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        query = query.filter(Review.created_at < end_dt)

    reviews = query.order_by(Review.created_at.desc(), Review.id.desc()).all()
    return [_to_review_read(r) for r in reviews]


@router.get("/{review_id}", response_model=ReviewRead)
def get_review(
    review_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ADMIN_REVIEW_ROLES)),
) -> ReviewRead:
    """Retrieves a single review by ID for the authenticated user's restaurant."""
    review = _review_query(db, current_user.restaurant_id).filter(Review.id == review_id).first()
    if not review:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found")
    return _to_review_read(review)


@router.delete("/{review_id}", status_code=status.HTTP_200_OK)
def delete_review(
    review_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ADMIN_REVIEW_ROLES)),
) -> dict:
    """Deletes a review (owner/manager only, tenant-scoped)."""
    review = (
        db.query(Review)
        .filter(
            Review.id == review_id,
            Review.restaurant_id == current_user.restaurant_id,
        )
        .first()
    )
    if not review:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found")

    db.delete(review)
    db.commit()
    clear_analytics_cache()

    logger.info("Review id=%s deleted by user %s (restaurant_id=%s)", review_id, current_user.id, current_user.restaurant_id)
    return {"message": "Review deleted successfully", "id": review_id}
