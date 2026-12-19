from typing import List
from app.schemas.cashier import CashierInvoiceRead


def _pdf_escape(text: str) -> str:
    """Escapes parentheses, backslashes, and non-ASCII characters for PDF literal strings."""
    ascii_text = text.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def generate_invoice_pdf_bytes(invoice: CashierInvoiceRead) -> bytes:
    """
    Generates a clean, single-page A4 PDF tax invoice using pure PDF 1.4 operators
    (no external PDF dependencies required).
    """
    lines: List[str] = []
    y = 795

    def add_text(x: int, y_pos: int, text: str, font: str = "F1", size: int = 10) -> None:
        lines.append(f"BT /{font} {size} Tf {x} {y_pos} Td ({_pdf_escape(text)}) Tj ET")

    def add_rule(y_pos: int) -> None:
        lines.append(f"0.6 w 45 {y_pos} m 550 {y_pos} l S")

    # Header
    add_text(45, y, invoice.restaurant_name, "F2", 16)
    y -= 18
    if invoice.restaurant_address:
        add_text(45, y, invoice.restaurant_address[:85], "F1", 9)
        y -= 14
    if invoice.restaurant_gstin:
        add_text(45, y, f"GSTIN: {invoice.restaurant_gstin}", "F1", 9)
        y -= 14

    add_text(415, 795, "TAX INVOICE", "F2", 14)
    add_text(415, 777, f"No: {invoice.invoice_number}", "F2", 10)
    add_text(415, 762, f"Date: {invoice.created_at.strftime('%Y-%m-%d %H:%M UTC')}", "F1", 9)

    y = min(y, 742)
    add_rule(y)
    y -= 18

    # Metadata
    add_text(45, y, f"Order #: {invoice.order_number}", "F2", 10)
    add_text(320, y, f"Table: {invoice.table_number or '-'}", "F1", 10)
    y -= 15
    add_text(45, y, f"Customer: {invoice.customer_name or 'Walk-in Guest'}", "F1", 10)
    add_text(320, y, f"Cashier: {invoice.cashier_name or '-'}", "F1", 10)
    y -= 15
    pay_method = invoice.payment_method.value if invoice.payment_method else "-"
    pay_status = invoice.payment_status.value if invoice.payment_status else invoice.status.value
    add_text(45, y, f"Payment Method: {pay_method}", "F1", 10)
    add_text(320, y, f"Payment Status: {pay_status}", "F1", 10)
    y -= 14

    add_rule(y)
    y -= 16

    # Items Table Header
    add_text(45, y, "Item", "F2", 10)
    add_text(335, y, "Qty", "F2", 10)
    add_text(395, y, "Unit Price", "F2", 10)
    add_text(485, y, "Line Total", "F2", 10)
    y -= 8
    add_rule(y)
    y -= 16

    for item in invoice.items:
        if y < 120:
            break
        add_text(45, y, item.item_name[:44], "F1", 10)
        add_text(335, y, str(item.quantity), "F1", 10)
        add_text(395, y, f"INR {item.unit_price:.2f}", "F1", 10)
        add_text(485, y, f"INR {item.subtotal:.2f}", "F1", 10)
        y -= 16

    y -= 4
    add_rule(y)
    y -= 18

    # Totals
    add_text(350, y, "Subtotal:", "F1", 10)
    add_text(485, y, f"INR {invoice.subtotal:.2f}", "F1", 10)
    y -= 15
    add_text(350, y, f"CGST ({invoice.cgst_rate}%):", "F1", 10)
    add_text(485, y, f"INR {invoice.cgst_amount:.2f}", "F1", 10)
    y -= 15
    add_text(350, y, f"SGST ({invoice.sgst_rate}%):", "F1", 10)
    add_text(485, y, f"INR {invoice.sgst_amount:.2f}", "F1", 10)
    y -= 15
    add_text(350, y, "Discount:", "F1", 10)
    add_text(485, y, f"INR {invoice.discount_amount:.2f}", "F1", 10)
    y -= 8
    add_rule(y)
    y -= 18

    add_text(350, y, "Grand Total:", "F2", 12)
    add_text(485, y, f"INR {invoice.grand_total:.2f}", "F2", 12)
    y -= 32

    add_text(45, y, "Thank you for dining with us!", "F1", 10)

    stream_data = "\n".join(lines).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        (
            f"6 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream\nendobj\n"
        ),
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: List[int] = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    pdf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(pdf)
