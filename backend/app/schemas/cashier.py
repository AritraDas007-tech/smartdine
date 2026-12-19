from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.order import OrderStatus
from app.models.payment import InvoiceStatus, PaymentMethod, PaymentStatus


ALLOWED_DUMMY_METHODS = {PaymentMethod.CASH, PaymentMethod.CARD, PaymentMethod.UPI}


class CashierOrderItemRead(BaseModel):
    """Line item displayed on cashier bill and invoice views."""
    id: int
    menu_item_id: int
    item_name: str
    quantity: int
    unit_price: Decimal
    subtotal: Decimal
    selected_modifiers: Optional[Any] = None

    model_config = ConfigDict(from_attributes=True)


class CashierPaymentRead(BaseModel):
    """Payment record summary."""
    id: int
    restaurant_id: int
    order_id: int
    order_number: Optional[str] = None
    table_number: Optional[str] = None
    amount: Decimal
    method: PaymentMethod
    status: PaymentStatus
    cashier_id: Optional[int] = None
    cashier_name: Optional[str] = None
    paid_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CashierInvoiceRead(BaseModel):
    """GST invoice representation with order items and payment metadata."""
    id: int
    restaurant_id: int
    restaurant_name: str
    restaurant_address: Optional[str] = None
    restaurant_gstin: Optional[str] = None
    order_id: int
    order_number: str
    table_number: Optional[str] = None
    invoice_number: str
    status: InvoiceStatus
    subtotal: Decimal
    cgst_rate: Decimal
    cgst_amount: Decimal
    sgst_rate: Decimal
    sgst_amount: Decimal
    discount_amount: Decimal
    grand_total: Decimal
    customer_name: Optional[str] = None
    cashier_name: Optional[str] = None
    payment_method: Optional[PaymentMethod] = None
    payment_status: Optional[PaymentStatus] = None
    items: List[CashierOrderItemRead] = Field(default_factory=list)
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CashierOrderRead(BaseModel):
    """Order representation for cashier billing."""
    id: int
    restaurant_id: int
    restaurant_name: Optional[str] = None
    table_session_id: int
    table_number: Optional[str] = None
    customer_name: Optional[str] = None
    order_number: str
    status: OrderStatus
    special_notes: Optional[str] = None
    subtotal: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    created_at: datetime
    updated_at: datetime
    items: List[CashierOrderItemRead]
    payment: Optional[CashierPaymentRead] = None
    invoice: Optional[CashierInvoiceRead] = None

    model_config = ConfigDict(from_attributes=True)


class CashierDashboardStats(BaseModel):
    """Top-level metrics displayed on the cashier dashboard."""
    pending_bills: int
    paid_today: int
    revenue_today: Decimal
    completed_orders: int


class GenerateBillRequest(BaseModel):
    """Optional discount input when generating a bill."""
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))


class BillSummaryResponse(BaseModel):
    """Calculated bill breakdown before payment collection."""
    order_id: int
    order_number: str
    restaurant_name: str
    table_number: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Decimal
    tax_amount: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    discount_amount: Decimal
    grand_total: Decimal
    payment_id: int
    payment_status: PaymentStatus
    items: List[CashierOrderItemRead]


class ProcessPaymentRequest(BaseModel):
    """Dummy payment request for Cash, Card, or UPI."""
    method: PaymentMethod
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))

    @field_validator("method", mode="before")
    @classmethod
    def normalize_method(cls, v: Any) -> PaymentMethod:
        if isinstance(v, str):
            upper = v.strip().upper()
            try:
                method = PaymentMethod(upper)
            except ValueError as exc:
                raise ValueError("Payment method must be Cash, Card, or UPI") from exc
        elif isinstance(v, PaymentMethod):
            method = v
        else:
            raise ValueError("Payment method must be Cash, Card, or UPI")

        if method not in ALLOWED_DUMMY_METHODS:
            raise ValueError("Only Cash, Card, or UPI are supported on the cashier terminal")
        return method


class PaymentCompleteResponse(BaseModel):
    """Result returned after successful dummy payment and invoice generation."""
    message: str
    order: CashierOrderRead
    payment: CashierPaymentRead
    invoice: CashierInvoiceRead
