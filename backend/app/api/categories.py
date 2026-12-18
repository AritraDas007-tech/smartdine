import math
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user, require_roles
from app.models.menu import Category
from app.models.user import User, UserRole
from app.schemas.category import CategoryCreate, CategoryUpdate, CategoryRead
from app.schemas.common import PaginatedResponse

router = APIRouter(prefix="/admin/categories", tags=["Admin Categories"])

READ_ROLES = [UserRole.owner, UserRole.manager, UserRole.chef, UserRole.waiter, UserRole.cashier]
WRITE_ROLES = [UserRole.owner, UserRole.manager]


@router.get("", response_model=PaginatedResponse[CategoryRead])
def list_categories(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    include_inactive: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*READ_ROLES))
):
    """Lists categories for the user's restaurant with pagination."""
    query = db.query(Category).filter(Category.restaurant_id == current_user.restaurant_id)
    if not include_inactive:
        query = query.filter(Category.is_active.is_(True))

    total = query.count()
    items = query.order_by(Category.display_order.asc(), Category.name.asc())\
        .offset((page - 1) * page_size)\
        .limit(page_size)\
        .all()

    total_pages = math.ceil(total / page_size) if total > 0 else 1

    return PaginatedResponse[CategoryRead](
        items=[CategoryRead.model_validate(c) for c in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages
    )


@router.post("", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Creates a new menu category for the restaurant."""
    category = Category(
        restaurant_id=current_user.restaurant_id,
        name=payload.name,
        description=payload.description,
        display_order=payload.display_order,
        is_active=payload.is_active
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


@router.get("/{category_id}", response_model=CategoryRead)
def get_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*READ_ROLES))
):
    """Retrieves a single category by ID."""
    category = db.query(Category).filter(
        Category.id == category_id,
        Category.restaurant_id == current_user.restaurant_id
    ).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    return category


@router.put("/{category_id}", response_model=CategoryRead)
def update_category(
    category_id: int,
    payload: CategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Updates an existing category."""
    category = db.query(Category).filter(
        Category.id == category_id,
        Category.restaurant_id == current_user.restaurant_id
    ).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")

    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(category, key, value)

    db.commit()
    db.refresh(category)
    return category


@router.delete("/{category_id}", status_code=status.HTTP_200_OK)
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Soft-deletes a category by setting is_active = False."""
    category = db.query(Category).filter(
        Category.id == category_id,
        Category.restaurant_id == current_user.restaurant_id
    ).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")

    category.is_active = False
    db.commit()
    return {"message": "Category soft-deleted successfully", "id": category_id}
