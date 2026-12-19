import html
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session, joinedload

from app.api.cashier import CASHIER_ROLES, _to_invoice_read
from app.api.deps import get_db, require_roles
from app.models.order import Order
from app.models.payment import Invoice, Payment
from app.models.table import TableSession
from app.models.user import User
from app.schemas.cashier import CashierInvoiceRead
from app.services.invoice_pdf import generate_invoice_pdf_bytes

router = APIRouter(prefix="/cashier/invoices", tags=["Cashier Invoices"])


def _invoice_query(db: Session, restaurant_id: int):
    """Base tenant-scoped Invoice query with eager-loaded order, items, restaurant, and payments."""
    return (
        db.query(Invoice)
        .options(
            joinedload(Invoice.order).joinedload(Order.order_items),
            joinedload(Invoice.order).joinedload(Order.restaurant),
            joinedload(Invoice.order).joinedload(Order.payments).joinedload(Payment.cashier),
            joinedload(Invoice.order).joinedload(Order.table_session).joinedload(TableSession.table),
        )
        .filter(Invoice.restaurant_id == restaurant_id)
    )


def _get_tenant_invoice(db: Session, restaurant_id: int, invoice_id: int) -> CashierInvoiceRead:
    invoice = _invoice_query(db, restaurant_id).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return _to_invoice_read(invoice)


def _render_printable_invoice_html(inv: CashierInvoiceRead) -> str:
    """Renders an escaped, print-ready HTML tax invoice with @media print CSS."""
    e = html.escape
    rows = "".join(
        f"<tr>"
        f"<td>{e(item.item_name)}</td>"
        f"<td class='num'>{item.quantity}</td>"
        f"<td class='num'>&#8377;{item.unit_price:.2f}</td>"
        f"<td class='num'>&#8377;{item.subtotal:.2f}</td>"
        f"</tr>"
        for item in inv.items
    )
    pay_method = inv.payment_method.value if inv.payment_method else "-"
    pay_status = inv.payment_status.value if inv.payment_status else inv.status.value

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Invoice {e(inv.invoice_number)}</title>
<style>
  body {{ font-family: Arial, sans-serif; color: #212529; margin: 24px; }}
  .invoice-box {{ max-width: 720px; margin: 0 auto; border: 1px solid #dee2e6; padding: 24px; border-radius: 8px; }}
  .header {{ display: flex; justify-content: space-between; border-bottom: 2px solid #1d3557; padding-bottom: 12px; margin-bottom: 16px; }}
  .rest-name {{ font-size: 20px; font-weight: 700; color: #1d3557; }}
  .meta {{ font-size: 13px; color: #495057; margin-top: 4px; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6px 16px; font-size: 14px; margin-bottom: 16px; }}
  table {{ width: 100%; border-collapse: collapse; margin-bottom: 16px; font-size: 14px; }}
  th, td {{ padding: 8px 6px; border-bottom: 1px solid #dee2e6; text-align: left; }}
  th.num, td.num {{ text-align: right; }}
  .totals {{ max-width: 300px; margin-left: auto; font-size: 14px; }}
  .total-row {{ display: flex; justify-content: space-between; padding: 4px 0; }}
  .grand {{ border-top: 2px solid #1d3557; margin-top: 6px; padding-top: 6px; font-size: 16px; font-weight: 700; }}
  @media print {{ body {{ margin: 0; }} .invoice-box {{ border: none; }} }}
</style>
</head>
<body>
  <div class="invoice-box">
    <div class="header">
      <div>
        <div class="rest-name">{e(inv.restaurant_name)}</div>
        <div class="meta">{e(inv.restaurant_address or '')}</div>
        <div class="meta">GSTIN: {e(inv.restaurant_gstin or '-')}</div>
      </div>
      <div style="text-align:right;">
        <div style="font-weight:700;font-size:16px;">TAX INVOICE</div>
        <div class="meta"><strong>{e(inv.invoice_number)}</strong></div>
        <div class="meta">{e(inv.created_at.strftime('%Y-%m-%d %H:%M UTC'))}</div>
      </div>
    </div>
    <div class="grid">
      <div><strong>Order #:</strong> {e(inv.order_number)}</div>
      <div><strong>Table:</strong> {e(inv.table_number or '-')}</div>
      <div><strong>Customer:</strong> {e(inv.customer_name or 'Walk-in Guest')}</div>
      <div><strong>Cashier:</strong> {e(inv.cashier_name or '-')}</div>
      <div><strong>Payment Method:</strong> {e(pay_method)}</div>
      <div><strong>Payment Status:</strong> {e(pay_status)}</div>
    </div>
    <table>
      <thead><tr><th>Item</th><th class="num">Qty</th><th class="num">Unit Price</th><th class="num">Line Total</th></tr></thead>
      <tbody>{rows}</tbody>
    </table>
    <div class="totals">
      <div class="total-row"><span>Subtotal</span><span>&#8377;{inv.subtotal:.2f}</span></div>
      <div class="total-row"><span>CGST ({inv.cgst_rate}%)</span><span>&#8377;{inv.cgst_amount:.2f}</span></div>
      <div class="total-row"><span>SGST ({inv.sgst_rate}%)</span><span>&#8377;{inv.sgst_amount:.2f}</span></div>
      <div class="total-row"><span>Discount</span><span>&#8377;{inv.discount_amount:.2f}</span></div>
      <div class="total-row grand"><span>Grand Total</span><span>&#8377;{inv.grand_total:.2f}</span></div>
    </div>
  </div>
</body>
</html>"""


@router.get("", response_model=List[CashierInvoiceRead])
def list_invoices(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> List[CashierInvoiceRead]:
    """Lists all generated GST invoices for the authenticated user's restaurant."""
    invoices = _invoice_query(db, current_user.restaurant_id).order_by(Invoice.id.desc()).all()
    return [_to_invoice_read(inv) for inv in invoices]


@router.get("/{invoice_id}", response_model=CashierInvoiceRead)
def get_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> CashierInvoiceRead:
    """Retrieves a single GST invoice by ID."""
    return _get_tenant_invoice(db, current_user.restaurant_id, invoice_id)


@router.get("/{invoice_id}/print", response_class=HTMLResponse)
def print_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> HTMLResponse:
    """Returns a print-ready HTML tax invoice with @media print styling."""
    inv = _get_tenant_invoice(db, current_user.restaurant_id, invoice_id)
    return HTMLResponse(content=_render_printable_invoice_html(inv))


@router.get("/{invoice_id}/download")
def download_invoice_pdf(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*CASHIER_ROLES)),
) -> Response:
    """Generates and streams a downloadable PDF tax invoice."""
    inv = _get_tenant_invoice(db, current_user.restaurant_id, invoice_id)
    pdf_bytes = generate_invoice_pdf_bytes(inv)
    headers = {
        "Content-Disposition": f'attachment; filename="invoice_{inv.invoice_number}.pdf"'
    }
    return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)
