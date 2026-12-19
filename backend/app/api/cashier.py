import logging
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db, require_roles
from app.core.config import settings
from app.models.order import Order, OrderStatus
from app.models.payment import Invoice, Payment, PaymentMethod, PaymentStatus
from app.models.table import TableSession
from app.models.user import User, UserRole
from app.schemas.cashier import (
    BillSummaryResponse,
    CashierDashboardStats,
    CashierInvoiceRead,
    CashierOrderItemRead,
    CashierOrderRead,
    CashierPaymentRead,
    GenerateBillRequest,
    PaymentCompleteResponse,
    ProcessPaymentRequest,
)
from app.services.invoice_service import create_invoice_for_order
from app.services.websocket_manager import ws_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/cashier", tags=["Cashier & Billing"])

CASHIER_ROLES = [UserRole.cashier, UserRole.manager, UserRole.owner]
CASHIER_VISIBLE_STATUSES = [OrderStatus.SERVED, OrderStatus.COMPLETED]
CENT = Decimal("0.01")


def _cashier_order_query(db: Session, restaurant_id: int):
    """Base tenant-scoped Order query with eager-loaded items, session, table, payment, and invoice."""
    return (
        db.query(Order)
        .options(
            joinedload(Order.order_items),
            joinedload(Order.restaurant),
            joinedload(Order.table_session).joinedload(TableSession.table),
            joinedload(Order.payments).joinedload(Payment.cashier),
            joinedload(Order.invoice),
        )
        .filter(Order.restaurant_id == restaurant_id)
    )


def _compute_bill_amounts(order: Order, discount_amount: Decimal) -> dict:
    """Calculates subtotal, CGST/SGST split, discount, and grand total using Decimal."""
    subtotal = Decimal(order.subtotal).quantize(CENT, rounding=ROUND_HALF_UP)
    tax_amount = Decimal(order.tax_amount).quantize(CENT, rounding=ROUND_HALF_UP)
    discount = Decimal(discount_amount).quantize(CENT, rounding=ROUND_HALF_UP)

    gross_total = subtotal + tax_amount
    if discount > gross_total:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Discount cannot exceed subtotal plus tax.",
        )

    cgst_amount = (tax_amount / Decimal("2")).quantize(CENT, rounding=ROUND_HALF_UP)
    sgst_amount = (tax_amount - cgst_amount).quantize(CENT, rounding=ROUND_HALF_UP)
    grand_total = (gross_total - discount).quantize(CENT, rounding=ROUND_HALF_UP)

    return {
        "subtotal": subtotal,
        "tax_amount": tax_amount,
        "cgst_amount": cgst_amount,
        "sgst_amount": sgst_amount,
        "discount_amount": discount,
        "grand_total": grand_total,
    }


def _to_payment_read(payment: Payment, order: Optional[Order] = None) -> CashierPaymentRead:
    target_order = order or payment.order
    table_number = (
        target_order.table_session.table.table_number
        if target_order and target_order.table_session and target_order.table_session.table
        else None
    )
    return CashierPaymentRead(
        id=payment.id,
        restaurant_id=payment.restaurant_id,
        order_id=payment.order_id,
        order_number=target_order.order_number if target_order else None,
        table_number=table_number,
        amount=payment.amount,
        method=payment.method,
        status=payment.status,
        cashier_id=payment.cashier_id,
        cashier_name=payment.cashier.full_name if payment.cashier else None,
        paid_at=payment.paid_at,
        created_at=payment.created_at,
    )


def _to_invoice_read(invoice: Invoice, order: Optional[Order] = None) -> CashierInvoiceRead:
    target_order = order or invoice.order
    table_number = (
        target_order.table_session.table.table_number
        if target_order and target_order.table_session and target_order.table_session.table
        else None
    )
    restaurant_name = (
        target_order.restaurant.name
        if target_order and target_order.restaurant
        else "SmartDine Restaurant"
    )
    restaurant_address = (
        target_order.restaurant.address
        if target_order and target_order.restaurant
        else None
    )
    restaurant_gstin = (
        (target_order.restaurant.gstin if target_order and target_order.restaurant else None)
        or settings.DEFAULT_GSTIN
        or None
    )
    paid_payment = None
    if target_order and target_order.payments:
        paid_payment = next(
            (p for p in target_order.payments if p.status in (PaymentStatus.PAID, PaymentStatus.SUCCESSFUL)),
            target_order.payments[-1],
        )

    return CashierInvoiceRead(
        id=invoice.id,
        restaurant_id=invoice.restaurant_id,
        restaurant_name=restaurant_name,
        restaurant_address=restaurant_address,
        restaurant_gstin=restaurant_gstin,
        order_id=invoice.order_id,
        order_number=target_order.order_number if target_order else str(invoice.order_id),
        table_number=table_number,
        invoice_number=invoice.invoice_number,
        status=invoice.status,
        subtotal=invoice.subtotal,
        cgst_rate=invoice.cgst_rate,
        cgst_amount=invoice.cgst_amount,
        sgst_rate=invoice.sgst_rate,
        sgst_amount=invoice.sgst_amount,
        discount_amount=invoice.discount_amount,
        grand_total=invoice.grand_total,
        customer_name=invoice.customer_name,
        cashier_name=paid_payment.cashier.full_name if paid_payment and paid_payment.cashier else None,
        payment_method=paid_payment.method if paid_payment else None,
        payment_status=paid_payment.status if paid_payment else None,
        items=[CashierOrderItemRead.model_validate(i) for i in (target_order.order_items if target_order else [])],
        created_at=invoice.created_at,
    )


def _to_cashier_order_read(order: Order) -> CashierOrderRead:
    table_number = (
        order.table_session.table.table_number
        if order.table_session and order.table_session.table
        else None
    )
    customer_name = order.table_session.customer_name if order.table_session else None
    latest_payment = order.payments[-1] if order.payments else None

    return CashierOrderRead(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name if order.restaurant else None,
        table_session_id=order.table_session_id,
        table_number=table_number,
        customer_name=customer_name,
        order_number=order.order_number,
        status=order.status,
        special_notes=order.special_notes,
        subtotal=order.subtotal,
        tax_amount=order.tax_amount,
        discount_amount=order.discount_amount,
        total_amount=order.total_amount,
        created_at=order.created_at,
        updated_at=order.updated_at,
        items=[CashierOrderItemRead.model_validate(item) for item in order.order_items],
        payment=_to_payment_read(latest_payment, order) if latest_payment else None,
        invoice=_to_invoice_read(order.invoice, order) if order.invoice else None,
    )


def _get_tenant_order(db: Session, restaurant_id: int, order_id: int) -> Order:
    order = _cashier_order_query(db, restaurant_id).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order


@router.get("/dashboard", response_model=CashierDashboardStats)
def get_cashier_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> CashierDashboardStats:
    """Returns real-time billing summary metrics for the cashier dashboard."""
    rid = current_user.restaurant_id

    pending_bills = (
        db.query(Order)
        .filter(Order.restaurant_id == rid, Order.status == OrderStatus.SERVED)
        .count()
    )
    completed_orders = (
        db.query(Order)
        .filter(Order.restaurant_id == rid, Order.status == OrderStatus.COMPLETED)
        .count()
    )

    today_utc = datetime.now(timezone.utc).date()
    paid_payments = (
        db.query(Payment)
        .filter(
            Payment.restaurant_id == rid,
            Payment.status.in_([PaymentStatus.PAID, PaymentStatus.SUCCESSFUL]),
        )
        .all()
    )

    paid_today = 0
    revenue_today = Decimal("0.00")
    for p in paid_payments:
        ts = p.paid_at or p.updated_at or p.created_at
        if ts and ts.date() == today_utc:
            paid_today += 1
            revenue_today += Decimal(p.amount)

    return CashierDashboardStats(
        pending_bills=pending_bills,
        paid_today=paid_today,
        revenue_today=revenue_today.quantize(CENT, rounding=ROUND_HALF_UP),
        completed_orders=completed_orders,
    )


@router.get("/orders", response_model=List[CashierOrderRead])
def list_cashier_orders(
    status_filter: Optional[OrderStatus] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> List[CashierOrderRead]:
    """Lists SERVED and COMPLETED orders for billing and receipt lookup."""
    query = _cashier_order_query(db, current_user.restaurant_id)
    if status_filter is not None:
        if status_filter not in CASHIER_VISIBLE_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Invalid cashier status filter '{status_filter.value}'. "
                    f"Allowed statuses: {', '.join(s.value for s in CASHIER_VISIBLE_STATUSES)}."
                ),
            )
        query = query.filter(Order.status == status_filter)
    else:
        query = query.filter(Order.status.in_(CASHIER_VISIBLE_STATUSES))

    orders = query.order_by(Order.updated_at.desc(), Order.id.desc()).all()
    return [_to_cashier_order_read(o) for o in orders]


@router.get("/orders/{order_id}", response_model=CashierOrderRead)
def get_cashier_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> CashierOrderRead:
    """Retrieves full billing details for a single order."""
    order = _get_tenant_order(db, current_user.restaurant_id, order_id)
    return _to_cashier_order_read(order)


@router.post("/orders/{order_id}/generate-bill", response_model=BillSummaryResponse)
def generate_bill(
    order_id: int,
    payload: Optional[GenerateBillRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> BillSummaryResponse:
    """
    Calculates bill totals for a SERVED order and creates/updates a PENDING payment record.
    Only SERVED orders may be billed.
    """
    order = _get_tenant_order(db, current_user.restaurant_id, order_id)
    if order.status != OrderStatus.SERVED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only SERVED orders can be billed (current status: '{order.status.value}').",
        )

    discount_input = payload.discount_amount if payload else order.discount_amount
    amounts = _compute_bill_amounts(order, discount_input)

    order.discount_amount = amounts["discount_amount"]
    order.total_amount = amounts["grand_total"]

    pending_payment = next(
        (p for p in order.payments if p.status == PaymentStatus.PENDING),
        None,
    )
    if pending_payment is None:
        pending_payment = Payment(
            restaurant_id=order.restaurant_id,
            order_id=order.id,
            amount=amounts["grand_total"],
            method=PaymentMethod.CASH,
            status=PaymentStatus.PENDING,
            cashier_id=current_user.id,
        )
        db.add(pending_payment)
    else:
        pending_payment.amount = amounts["grand_total"]
        pending_payment.cashier_id = current_user.id

    db.commit()
    db.refresh(pending_payment)

    table_number = (
        order.table_session.table.table_number
        if order.table_session and order.table_session.table
        else None
    )
    return BillSummaryResponse(
        order_id=order.id,
        order_number=order.order_number,
        restaurant_name=order.restaurant.name if order.restaurant else "SmartDine Restaurant",
        table_number=table_number,
        customer_name=order.table_session.customer_name if order.table_session else None,
        subtotal=amounts["subtotal"],
        tax_amount=amounts["tax_amount"],
        cgst_amount=amounts["cgst_amount"],
        sgst_amount=amounts["sgst_amount"],
        discount_amount=amounts["discount_amount"],
        grand_total=amounts["grand_total"],
        payment_id=pending_payment.id,
        payment_status=pending_payment.status,
        items=[CashierOrderItemRead.model_validate(i) for i in order.order_items],
    )


@router.post("/orders/{order_id}/payment", response_model=PaymentCompleteResponse)
async def process_payment(
    order_id: int,
    payload: ProcessPaymentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> PaymentCompleteResponse:
    """
    Processes a dummy payment (Cash, Card, UPI) for a SERVED order:
    1. Transitions payment PENDING -> PAID and records method, timestamp, and cashier.
    2. Generates a GST Invoice record.
    3. Marks the order COMPLETED.
    4. Broadcasts `payment_completed` and `order_completed` via WebSocket.
    """
    order = _get_tenant_order(db, current_user.restaurant_id, order_id)
    if order.status != OrderStatus.SERVED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only SERVED orders can be paid and completed (current status: '{order.status.value}').",
        )

    if any(p.status in (PaymentStatus.PAID, PaymentStatus.SUCCESSFUL) for p in order.payments):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment has already been completed for this order.",
        )

    discount_input = payload.discount_amount if payload.discount_amount > Decimal("0.00") else order.discount_amount
    amounts = _compute_bill_amounts(order, discount_input)
    now = datetime.now(timezone.utc)

    payment = next((p for p in order.payments if p.status == PaymentStatus.PENDING), None)
    if payment is None:
        payment = Payment(
            restaurant_id=order.restaurant_id,
            order_id=order.id,
            amount=amounts["grand_total"],
            method=payload.method,
            status=PaymentStatus.PAID,
            cashier_id=current_user.id,
            paid_at=now,
        )
        db.add(payment)
    else:
        payment.amount = amounts["grand_total"]
        payment.method = payload.method
        payment.status = PaymentStatus.PAID
        payment.cashier_id = current_user.id
        payment.paid_at = now

    order.discount_amount = amounts["discount_amount"]
    order.total_amount = amounts["grand_total"]
    order.status = OrderStatus.COMPLETED

    try:
        create_invoice_for_order(
            db=db,
            order=order,
            subtotal=amounts["subtotal"],
            cgst_amount=amounts["cgst_amount"],
            sgst_amount=amounts["sgst_amount"],
            discount_amount=amounts["discount_amount"],
            grand_total=amounts["grand_total"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    db.commit()

    order = _get_tenant_order(db, current_user.restaurant_id, order.id)
    order_read = _to_cashier_order_read(order)
    payment_read = order_read.payment
    invoice_read = order_read.invoice

    logger.info(
        "Order %s paid (%s %s) and COMPLETED by cashier %s (restaurant_id=%s)",
        order.order_number,
        payload.method.value,
        amounts["grand_total"],
        current_user.id,
        current_user.restaurant_id,
    )

    await ws_manager.emit_payment_completed(
        restaurant_id=order.restaurant_id,
        table_session_id=order.table_session_id,
        payment_data=payment_read.model_dump(mode="json"),
        order_data=order_read.model_dump(mode="json"),
    )

    return PaymentCompleteResponse(
        message=f"Payment received via {payload.method.value}. Order #{order.order_number} completed.",
        order=order_read,
        payment=payment_read,
        invoice=invoice_read,
    )


@router.get("/payments", response_model=List[CashierPaymentRead])
def list_payments(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> List[CashierPaymentRead]:
    """Lists payment records for the authenticated user's restaurant."""
    payments = (
        db.query(Payment)
        .options(
            joinedload(Payment.cashier),
            joinedload(Payment.order).joinedload(Order.table_session).joinedload(TableSession.table),
        )
        .filter(Payment.restaurant_id == current_user.restaurant_id)
        .order_by(Payment.id.desc())
        .all()
    )
    return [_to_payment_read(p) for p in payments]
