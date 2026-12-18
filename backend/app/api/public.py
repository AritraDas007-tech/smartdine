import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.qr import decode_table_qr_token
from app.models.restaurant import Restaurant
from app.models.table import Table
from app.schemas.table import TableResolveResponse

router = APIRouter(prefix="/public", tags=["Public Endpoints"])


@router.get("/resolve-table", response_model=TableResolveResponse)
def resolve_table(
    t: str = Query(..., description="Signed table QR token"),
    db: Session = Depends(get_db)
):
    """
    Validates a signed QR token and resolves restaurant name and table number.
    Returns 400 if token is tampered/invalid, or 410 if token version is invalidated.
    """
    try:
        payload = decode_table_qr_token(t)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="QR code token has expired"
        )
    except (jwt.PyJWTError, ValueError) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid or tampered QR code token: {str(e)}"
        )

    restaurant_id = payload.get("restaurant_id")
    table_id = payload.get("table_id")
    token_version = payload.get("qr_version")

    if not restaurant_id or not table_id or not token_version:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing required claims in QR token"
        )

    restaurant = db.query(Restaurant).filter(
        Restaurant.id == restaurant_id,
        Restaurant.is_active.is_(True)
    ).first()
    if not restaurant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Restaurant not found or inactive"
        )

    table = db.query(Table).filter(
        Table.id == table_id,
        Table.restaurant_id == restaurant_id,
        Table.is_active.is_(True)
    ).first()
    if not table:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Table not found or inactive"
        )

    # Invalidation check: verify token_version matches table's current qr_code_token
    if table.qr_code_token != token_version:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This QR code is no longer valid. Please ask restaurant staff for an updated QR code."
        )

    return TableResolveResponse(
        is_valid=True,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        table_id=table.id,
        table_number=table.table_number,
        capacity=table.capacity
    )
