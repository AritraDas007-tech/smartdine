import io
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional
import jwt
import qrcode
from qrcode.image.pil import PilImage
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings, get_app_base_url
from app.models.restaurant import Restaurant
from app.models.table import Table


logger = logging.getLogger(__name__)


def generate_table_qr_token(restaurant_id: int, table_id: int, qr_version: str) -> str:
    """
    Generates a cryptographically signed JWT token for a specific restaurant and table.
    Includes qr_version to allow instant invalidation upon token regeneration.
    """
    payload = {
        "sub": "table_qr",
        "restaurant_id": restaurant_id,
        "table_id": table_id,
        "qr_version": qr_version,
        "iat": int(datetime.now(timezone.utc).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_table_qr_token(token: str) -> Dict[str, Any]:
    """
    Decodes and validates the signature of a table QR token.
    Raises jwt.PyJWTError if invalid or tampered.
    """
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM]
    )
    if payload.get("sub") != "table_qr":
        raise jwt.InvalidTokenError("Token subject is not table_qr")
    return payload


def build_customer_table_url(token: str, request: Optional[Any] = None) -> str:
    """
    Builds the full customer landing URL with the table token query param
    using `get_app_base_url(request)`.
    """
    base_url = get_app_base_url(request)
    logger.debug("Generating QR using Base URL=%s", base_url)
    return f"{base_url}/customer/?t={token}"


def resolve_active_table_from_qr_token(db: Session, token: str) -> Table:
    """
    Resolves an active Table from either the short `table.qr_code_token`
    stored on the table or a signed table QR JWT.
    """
    cleaned = (token or "").strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing QR code token",
        )

    # Support legacy/signed JWT tokens (3 dot-separated segments)
    if cleaned.count(".") == 2:
        try:
            payload = decode_table_qr_token(cleaned)
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="QR code token has expired",
            )
        except (jwt.PyJWTError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or tampered QR code token: {str(exc)}",
            )

        restaurant_id = payload.get("restaurant_id")
        table_id = payload.get("table_id")
        qr_version = payload.get("qr_version")
        if not restaurant_id or not table_id or not qr_version:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Missing required claims in QR token",
            )

        table = (
            db.query(Table)
            .join(Restaurant, Restaurant.id == Table.restaurant_id)
            .filter(
                Table.id == table_id,
                Table.restaurant_id == restaurant_id,
                Table.is_active.is_(True),
                Restaurant.is_active.is_(True),
            )
            .first()
        )
        if not table:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Table not found or inactive",
            )
        if table.qr_code_token != qr_version:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This QR code is no longer valid. Please ask restaurant staff for an updated QR code.",
            )
        return table

    # Direct short table token lookup
    table = (
        db.query(Table)
        .join(Restaurant, Restaurant.id == Table.restaurant_id)
        .filter(
            Table.qr_code_token == cleaned,
            Table.is_active.is_(True),
            Restaurant.is_active.is_(True),
        )
        .first()
    )
    if not table:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired QR code token",
        )
    return table


def generate_qr_code_png_bytes(data: str) -> bytes:
    """
    Generates a high-contrast PNG byte representation of a QR code using Pillow.
    """
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(data)
    qr.make(fit=True)

    img = qr.make_image(image_factory=PilImage, fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()
