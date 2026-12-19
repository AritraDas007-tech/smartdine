from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from sqlalchemy.orm import Session

from app.models.order import Order
from app.models.payment import Invoice, InvoiceStatus


def generate_next_invoice_number(db: Session, year: Optional[int] = None) -> str:
    """
    Generates a sequential invoice number in the format `INV-YYYY-000001`.
    Scans the latest invoice matching the current year prefix to increment safely.
    """
    target_year = year or datetime.now(timezone.utc).year
    prefix = f"INV-{target_year}-"

    latest = (
        db.query(Invoice.invoice_number)
        .filter(Invoice.invoice_number.like(f"{prefix}%"))
        .order_by(Invoice.id.desc())
        .first()
    )

    next_seq = 1
    if latest and latest[0]:
        suffix = latest[0].replace(prefix, "", 1)
        if suffix.isdigit():
            next_seq = int(suffix) + 1

    return f"{prefix}{next_seq:06d}"


def create_invoice_for_order(
    db: Session,
    order: Order,
    subtotal: Decimal,
    cgst_amount: Decimal,
    sgst_amount: Decimal,
    discount_amount: Decimal,
    grand_total: Decimal,
) -> Invoice:
    """
    Creates a single GST Invoice for a paid order.
    Raises ValueError if an invoice already exists for the order (prevents duplicates).
    """
    existing = db.query(Invoice).filter(Invoice.order_id == order.id).first()
    if existing is not None:
        raise ValueError(f"Invoice already exists for order #{order.order_number}")

    invoice = Invoice(
        restaurant_id=order.restaurant_id,
        order_id=order.id,
        invoice_number=generate_next_invoice_number(db),
        status=InvoiceStatus.PAID,
        subtotal=subtotal,
        cgst_rate=Decimal("2.50"),
        cgst_amount=cgst_amount,
        sgst_rate=Decimal("2.50"),
        sgst_amount=sgst_amount,
        discount_amount=discount_amount,
        grand_total=grand_total,
        customer_name=order.table_session.customer_name if order.table_session else None,
    )
    db.add(invoice)
    return invoice
