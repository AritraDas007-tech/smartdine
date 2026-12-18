import io
from datetime import datetime, timezone
from typing import Any, Dict
import jwt
import qrcode
from app.core.config import settings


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


def build_customer_table_url(token: str) -> str:
    """Builds the full customer landing URL with the signed token query param."""
    return f"{settings.FRONTEND_URL}/customer/index.html?t={token}"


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

    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()
