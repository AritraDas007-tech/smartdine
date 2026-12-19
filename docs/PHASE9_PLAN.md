# SmartDine AI — Phase 9 Implementation Plan & Architecture: Invoice Generation & Printing

**Document Version:** 1.0  
**Status:** Implemented  
**Scope:** Phase 9 GST Invoice generation service (`INV-YYYY-000001`), duplicate prevention, printable HTML & PDF invoice endpoints (`/cashier/invoices*`), responsive Invoice viewer/print page (`frontend/cashier/invoices.*`), and automated pytest tests.

---

## 1. Overview

Phase 9 extends the Cashier & Billing module with **GST-compliant Tax Invoice Generation, Printing, and PDF Download**. Every paid order automatically receives a single, sequentially numbered invoice (`INV-YYYY-000001`) persisted in the `invoices` table, with dedicated endpoints and UI for viewing, browser printing (`@media print`), and downloading a generated PDF document.

---

## 2. Objectives

1. **Sequential Invoice Numbering**: Auto-generate unique invoice numbers in `INV-YYYY-000001` format.
2. **Duplicate Prevention**: Enforce a strict 1:1 relationship between a completed order and its invoice both in service logic (`create_invoice_for_order`) and database schema (`order_id` unique constraint).
3. **Complete Tax Invoice Fields**: Expose Invoice Number, Order Number, Restaurant Name, Restaurant Address, GSTIN (restaurant-level or configurable `DEFAULT_GSTIN`), Customer Name, Table Number, Order Items (qty, unit price, line total), Subtotal, CGST/SGST, Discount, Grand Total, Payment Method, Payment Status, Cashier, and Date & Time.
4. **Print & PDF Download Endpoints**: Serve print-ready HTML (`GET /cashier/invoices/{id}/print`) and downloadable PDF (`GET /cashier/invoices/{id}/download`) without adding external PDF dependencies.
5. **Frontend Invoice Page**: Provide `frontend/cashier/invoices.html` with search, invoice list, detailed tax invoice sheet, Print button (`@media print`), and authenticated Download PDF button.

---

## 3. Folder / File Changes

```text
smartdine/
├── backend/
│   ├── app/
│   │   ├── main.py                              # Registered invoices_router
│   │   ├── core/config.py                       # Added DEFAULT_GSTIN setting
│   │   ├── schemas/cashier.py                   # Extended CashierInvoiceRead (address, GSTIN, cashier)
│   │   ├── api/
│   │   │   ├── cashier.py                       # Integrated create_invoice_for_order()
│   │   │   └── invoices.py                      # /cashier/invoices, /{id}, /{id}/print, /{id}/download
│   │   └── services/
│   │       ├── invoice_service.py               # Sequential numbering & duplicate-safe creation
│   │       └── invoice_pdf.py                   # Pure-Python PDF 1.4 tax invoice generator
│   └── tests/
│       └── test_invoices.py                     # Numbering, duplicate, print, PDF, RBAC & tenancy tests
├── frontend/
│   └── cashier/
│       ├── index.html                           # Added navigation link to Invoices page
│       ├── invoices.html                        # Invoice list, details & print layout
│       ├── invoices.css                         # Responsive layout + @media print stylesheet
│       └── invoices.js                          # Authenticated invoice list, print & PDF download
└── docs/
    └── PHASE9_PLAN.md                           # This Phase 9 documentation
```

---

## 4. API Endpoints

| Method | Endpoint | Allowed Roles | Response Type | Description |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/cashier/invoices` | `cashier`, `manager`, `owner` | `application/json` | List all invoices for the restaurant. |
| `GET` | `/cashier/invoices/{id}` | `cashier`, `manager`, `owner` | `application/json` | Retrieve full invoice details. |
| `GET` | `/cashier/invoices/{id}/print` | `cashier`, `manager`, `owner` | `text/html` | Render escaped, `@media print` HTML invoice. |
| `GET` | `/cashier/invoices/{id}/download` | `cashier`, `manager`, `owner` | `application/pdf` | Stream generated PDF invoice attachment. |

---

## 5. PDF Generation & Printing

- **PDF Generator (`app/services/invoice_pdf.py`)**: Generates a valid single-page A4 `%PDF-1.4` document using Type1 `Helvetica` / `Helvetica-Bold` fonts and vector rules, with zero third-party binary dependencies.
- **Browser Print (`frontend/cashier/invoices.css`)**: `@media print` hides navigation, search/list panels (`.no-print`), and buttons so only the formatted `.invoice-sheet` prints cleanly.

---

## 6. Security & RBAC

- All `/cashier/invoices*` endpoints require `require_roles(UserRole.cashier, UserRole.manager, UserRole.owner)`.
- `waiter` and `chef` receive `403 Forbidden`; customer/unauthenticated callers receive `401 Unauthorized`.
- All queries filter by `Invoice.restaurant_id == current_user.restaurant_id` (`404 Not Found` for cross-tenant IDs).
- HTML print output escapes all dynamic fields via `html.escape()`; frontend uses `escapeHtml()`.

---

## 7. Testing

Run invoice and cashier tests:
```powershell
d:\smartdine\.venv\Scripts\pytest.exe backend/tests/test_invoices.py backend/tests/test_cashier.py -v
```
Covered scenarios:
- Sequential `INV-YYYY-000001` numbering across multiple paid orders
- Duplicate invoice prevention (both API `400` and service `ValueError`)
- Invoice list, detail, HTML print (`text/html`, `@media print`), and PDF download (`application/pdf`, `%PDF-1.4` header & `%%EOF`)
- RBAC (`cashier`, `manager`, `owner` allowed; `waiter`, `chef` `403`) and cross-restaurant isolation (`404`)
