from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.qr import resolve_active_table_from_qr_token
from app.schemas.table import TableResolveResponse

router = APIRouter(prefix="/public", tags=["Public Endpoints"])


@router.get("/resolve-table", response_model=TableResolveResponse)
def resolve_table(
    t: str = Query(..., description="Table QR token"),
    db: Session = Depends(get_db)
):
    """
    Validates a table QR token (short table token or signed JWT) and resolves
    restaurant name and table number.
    """
    table = resolve_active_table_from_qr_token(db, t)

    return TableResolveResponse(
        is_valid=True,
        restaurant_id=table.restaurant_id,
        restaurant_name=table.restaurant.name,
        table_id=table.id,
        table_number=table.table_number,
        capacity=table.capacity
    )
