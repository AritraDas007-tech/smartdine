import math
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_roles, get_current_user_from_token_str
from app.core.qr import (
    generate_table_qr_token,
    build_customer_table_url,
    generate_qr_code_png_bytes,
)
from app.models.table import Table, TableStatus
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.table import TableCreate, TableUpdate, TableRead

router = APIRouter(prefix="/admin/tables", tags=["Admin Tables"])

optional_bearer = HTTPBearer(auto_error=False)

READ_ROLES = [UserRole.owner, UserRole.manager, UserRole.chef, UserRole.waiter, UserRole.cashier]
WRITE_ROLES = [UserRole.owner, UserRole.manager]


def enrich_table_read(table: Table, request: Optional[Request] = None) -> TableRead:
    """Helper to attach signed QR token and short table QR URL to a TableRead schema."""
    token = generate_table_qr_token(
        restaurant_id=table.restaurant_id,
        table_id=table.id,
        qr_version=table.qr_code_token
    )
    customer_url = build_customer_table_url(table.qr_code_token, request=request)
    download_url = f"/admin/tables/{table.id}/qr"

    return TableRead(
        id=table.id,
        restaurant_id=table.restaurant_id,
        table_number=table.table_number,
        capacity=table.capacity,
        status=table.status,
        is_active=table.is_active,
        qr_code_token=table.qr_code_token,
        qr_token=token,
        qr_customer_url=customer_url,
        qr_download_url=download_url,
        created_at=table.created_at,
        updated_at=table.updated_at
    )


@router.get("", response_model=PaginatedResponse[TableRead])
def list_tables(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    include_inactive: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*READ_ROLES))
):
    """Lists tables for user's restaurant with computed signed QR tokens."""
    query = db.query(Table).filter(Table.restaurant_id == current_user.restaurant_id)
    if not include_inactive:
        query = query.filter(Table.is_active.is_(True))

    total = query.count()
    tables = query.order_by(Table.table_number.asc())\
        .offset((page - 1) * page_size)\
        .limit(page_size)\
        .all()

    total_pages = math.ceil(total / page_size) if total > 0 else 1

    return PaginatedResponse[TableRead](
        items=[enrich_table_read(t, request=request) for t in tables],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages
    )


@router.post("", response_model=TableRead, status_code=status.HTTP_201_CREATED)
def create_table(
    request: Request,
    payload: TableCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Creates a new table and auto-generates a signed QR token version."""
    existing = db.query(Table).filter(
        Table.restaurant_id == current_user.restaurant_id,
        Table.table_number == payload.table_number
    ).first()
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Table number '{payload.table_number}' already exists in this restaurant"
        )

    qr_token_version = uuid.uuid4().hex

    table = Table(
        restaurant_id=current_user.restaurant_id,
        table_number=payload.table_number,
        capacity=payload.capacity,
        qr_code_token=qr_token_version,
        status=TableStatus.available,
        is_active=payload.is_active
    )
    db.add(table)
    db.commit()
    db.refresh(table)

    return enrich_table_read(table, request=request)


@router.get("/{table_id}", response_model=TableRead)
def get_table(
    table_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*READ_ROLES))
):
    """Gets details for a single table."""
    table = db.query(Table).filter(
        Table.id == table_id,
        Table.restaurant_id == current_user.restaurant_id
    ).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")

    return enrich_table_read(table, request=request)


@router.put("/{table_id}", response_model=TableRead)
def update_table(
    table_id: int,
    request: Request,
    payload: TableUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Updates table details."""
    table = db.query(Table).filter(
        Table.id == table_id,
        Table.restaurant_id == current_user.restaurant_id
    ).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")

    if payload.table_number and payload.table_number != table.table_number:
        existing = db.query(Table).filter(
            Table.restaurant_id == current_user.restaurant_id,
            Table.table_number == payload.table_number
        ).first()
        if existing:
            raise HTTPException(
                status_code=400,
                detail=f"Table number '{payload.table_number}' already exists in this restaurant"
            )

    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(table, key, value)

    db.commit()
    db.refresh(table)
    return enrich_table_read(table, request=request)


@router.delete("/{table_id}", status_code=status.HTTP_200_OK)
def delete_table(
    table_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """Soft-deletes a table."""
    table = db.query(Table).filter(
        Table.id == table_id,
        Table.restaurant_id == current_user.restaurant_id
    ).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")

    table.is_active = False
    db.commit()
    return {"message": "Table soft-deleted successfully", "id": table_id}


@router.get("/{table_id}/qr")
def download_table_qr(
    table_id: int,
    request: Request,
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(optional_bearer)
):
    """Generates and streams a PNG QR code encoding the customer ordering URL."""
    raw_token = None
    if credentials:
        raw_token = credentials.credentials
    elif token:
        raw_token = token

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required",
            headers={"WWW-Authenticate": "Bearer"}
        )

    user = get_current_user_from_token_str(raw_token, db)
    user_role_val = user.role.value if isinstance(user.role, UserRole) else str(user.role)
    if user_role_val not in [r.value for r in READ_ROLES]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    table = db.query(Table).filter(
        Table.id == table_id,
        Table.restaurant_id == user.restaurant_id
    ).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")

    customer_url = build_customer_table_url(table.qr_code_token, request=request)
    png_bytes = generate_qr_code_png_bytes(customer_url)

    headers = {
        "Content-Disposition": f'attachment; filename="table_{table.table_number}_qr.png"',
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0",
    }
    return Response(content=png_bytes, media_type="image/png", headers=headers)


@router.post("/{table_id}/regenerate-qr", response_model=TableRead)
def regenerate_table_qr(
    table_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*WRITE_ROLES))
):
    """
    Invalidates the existing QR token by issuing a new version token.
    Any previously printed QR codes will be rejected by /public/resolve-table.
    """
    table = db.query(Table).filter(
        Table.id == table_id,
        Table.restaurant_id == current_user.restaurant_id
    ).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")

    table.qr_code_token = uuid.uuid4().hex
    db.commit()
    db.refresh(table)

    return enrich_table_read(table, request=request)
