import math
import os
import uuid
from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from PIL import Image
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db, require_roles
from app.core.config import settings
from app.models.menu import Category, MenuItem, Modifier
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.menu_item import (
    MenuItemCreate,
    MenuItemUpdate,
    MenuItemRead,
    AvailabilityToggleRequest,
    ModifierCreate,
    ModifierUpdate,
    ModifierRead,
)

router = APIRouter(prefix="/admin", tags=["Admin Menu Items & Modifiers"])

READ_ROLES = [UserRole.owner, UserRole.manager, UserRole.chef, UserRole.waiter, UserRole.cashier]
WRITE_ROLES = [UserRole.owner, UserRole.manager]
AVAILABILITY_ROLES = [UserRole.owner, UserRole.manager, UserRole.chef]

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024


# ---------------- MENU ITEMS ----------------

@router.get("/menu-items", response_model=PaginatedResponse[MenuItemRead])
def list_menu_items(
    category_id: Optional[int] = Query(None),
    is_available: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    include_inactive: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*READ_ROLES))
):
    """Lists menu items with filtering and pagination."""
    query = db.query(MenuItem).options(joinedload(MenuItem.modifiers))\
        .filter(MenuItem.restaurant_id == current_user.restaurant_id)

    if not include_inactive:
        query = query.filter(MenuItem.is_active.is_(True))
    if category_id is not None:
        query = query.filter(MenuItem.category_id == category_id)
    if is_available is not None:
        query = query.filter(MenuItem.is_available == is_available)
    if search:
        query = query.filter(MenuItem.name.ilike(f"%{search.strip()}%"))

    total = query.count()
    items = query.order_by(MenuItem.name.asc())\
        .offset((page - 1) * page_size)\
        .limit(page_size)\
        .all()

    total_pages = math.ceil(total / page_size) if total > 0 else 1

    return PaginatedResponse[MenuItemRead](
        items=[MenuItemRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages
    )


@router.post("/menu-items", response_model=MenuItemRead, status_code=status.HTTP_201_CREATED)
def create_menu_item(
    payload: MenuItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Creates a new menu item."""
    # Verify category belongs to same restaurant
    category = db.query(Category).filter(
        Category.id == payload.category_id,
        Category.restaurant_id == current_user.restaurant_id
    ).first()
    if not category:
        raise HTTPException(status_code=400, detail="Invalid category_id for this restaurant")

    item = MenuItem(
        restaurant_id=current_user.restaurant_id,
        category_id=payload.category_id,
        name=payload.name,
        description=payload.description,
        price=payload.price,
        is_veg=payload.is_veg,
        is_available=payload.is_available,
        is_active=payload.is_active,
        image_url=payload.image_url,
        preparation_time_minutes=payload.preparation_time_minutes,
        gst_rate=payload.gst_rate
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("/menu-items/{item_id}", response_model=MenuItemRead)
def get_menu_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*READ_ROLES))
):
    """Gets details for a single menu item."""
    item = db.query(MenuItem).options(joinedload(MenuItem.modifiers)).filter(
        MenuItem.id == item_id,
        MenuItem.restaurant_id == current_user.restaurant_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")
    return item


@router.put("/menu-items/{item_id}", response_model=MenuItemRead)
def update_menu_item(
    item_id: int,
    payload: MenuItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Updates a menu item."""
    item = db.query(MenuItem).filter(
        MenuItem.id == item_id,
        MenuItem.restaurant_id == current_user.restaurant_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")

    if payload.category_id is not None:
        cat = db.query(Category).filter(
            Category.id == payload.category_id,
            Category.restaurant_id == current_user.restaurant_id
        ).first()
        if not cat:
            raise HTTPException(status_code=400, detail="Invalid category_id for this restaurant")

    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(item, key, value)

    db.commit()
    db.refresh(item)
    return item


@router.patch("/menu-items/{item_id}/availability", response_model=MenuItemRead)
def toggle_availability(
    item_id: int,
    payload: AvailabilityToggleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*AVAILABILITY_ROLES))
):
    """Toggles availability of a menu item (allowed for owner, manager, chef)."""
    item = db.query(MenuItem).filter(
        MenuItem.id == item_id,
        MenuItem.restaurant_id == current_user.restaurant_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")

    item.is_available = payload.is_available
    db.commit()
    db.refresh(item)
    return item


@router.delete("/menu-items/{item_id}", status_code=status.HTTP_200_OK)
def delete_menu_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Soft-deletes a menu item."""
    item = db.query(MenuItem).filter(
        MenuItem.id == item_id,
        MenuItem.restaurant_id == current_user.restaurant_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")

    item.is_active = False
    db.commit()
    return {"message": "Menu item soft-deleted successfully", "id": item_id}


@router.post("/menu-items/{item_id}/image")
async def upload_menu_item_image(
    item_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Uploads and associates an image with a menu item (max 2 MB, jpg/png/webp)."""
    item = db.query(MenuItem).filter(
        MenuItem.id == item_id,
        MenuItem.restaurant_id == current_user.restaurant_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")

    # Validate file extension
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid file extension. Allowed: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}"
        )

    # Validate mime type
    if file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid content type. Allowed: {', '.join(sorted(ALLOWED_MIME_TYPES))}"
        )

    content = await file.read()
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB"
        )

    # Validate image integrity via Pillow
    try:
        from io import BytesIO
        img = Image.open(BytesIO(content))
        img.verify()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is not a valid or readable image"
        )

    # Generate unique filename
    random_filename = f"{uuid.uuid4().hex}{ext}"
    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / random_filename

    with open(file_path, "wb") as f:
        f.write(content)

    image_url = f"/uploads/{random_filename}"
    item.image_url = image_url
    db.commit()
    db.refresh(item)

    return {"message": "Image uploaded successfully", "image_url": image_url}


# ---------------- MODIFIERS ----------------

@router.get("/menu-items/{item_id}/modifiers", response_model=List[ModifierRead])
def list_modifiers(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*READ_ROLES))
):
    """Lists all active modifiers for a menu item."""
    item = db.query(MenuItem).filter(
        MenuItem.id == item_id,
        MenuItem.restaurant_id == current_user.restaurant_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")

    return db.query(Modifier).filter(
        Modifier.menu_item_id == item_id,
        Modifier.restaurant_id == current_user.restaurant_id,
        Modifier.is_active.is_(True)
    ).order_by(Modifier.group_name.asc(), Modifier.name.asc()).all()


@router.post("/menu-items/{item_id}/modifiers", response_model=ModifierRead, status_code=status.HTTP_201_CREATED)
def create_modifier(
    item_id: int,
    payload: ModifierCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Creates a modifier option for a menu item."""
    item = db.query(MenuItem).filter(
        MenuItem.id == item_id,
        MenuItem.restaurant_id == current_user.restaurant_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Menu item not found")

    modifier = Modifier(
        restaurant_id=current_user.restaurant_id,
        menu_item_id=item_id,
        group_name=payload.group_name,
        name=payload.name,
        price_delta=payload.price_delta,
        is_available=payload.is_available,
        is_active=payload.is_active
    )
    db.add(modifier)
    db.commit()
    db.refresh(modifier)
    return modifier


@router.put("/modifiers/{modifier_id}", response_model=ModifierRead)
def update_modifier(
    modifier_id: int,
    payload: ModifierUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Updates an existing modifier."""
    modifier = db.query(Modifier).filter(
        Modifier.id == modifier_id,
        Modifier.restaurant_id == current_user.restaurant_id
    ).first()
    if not modifier:
        raise HTTPException(status_code=404, detail="Modifier not found")

    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(modifier, key, value)

    db.commit()
    db.refresh(modifier)
    return modifier


@router.delete("/modifiers/{modifier_id}", status_code=status.HTTP_200_OK)
def delete_modifier(
    modifier_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Soft-deletes a modifier."""
    modifier = db.query(Modifier).filter(
        Modifier.id == modifier_id,
        Modifier.restaurant_id == current_user.restaurant_id
    ).first()
    if not modifier:
        raise HTTPException(status_code=404, detail="Modifier not found")

    modifier.is_active = False
    db.commit()
    return {"message": "Modifier deleted successfully", "id": modifier_id}
