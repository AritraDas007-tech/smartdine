/**
 * SmartDine AI - Tax Invoices Viewer, Print & PDF Download
 */
import { apiRequest } from '../shared/api.js';
import { requireAuth, logout } from '../shared/auth.js';
import { escapeHtml, formatDateTime, formatPrice, showToast } from '../shared/utils.js';

const currentUser = requireAuth(['cashier', 'manager', 'owner']);

const userDisplayNameEl = document.getElementById('user-display-name');
const btnLogout = document.getElementById('btn-logout');
const errorEl = document.getElementById('inv-error');
const searchInputEl = document.getElementById('inv-search');
const loadingEl = document.getElementById('inv-loading');
const emptyEl = document.getElementById('inv-empty');
const listEl = document.getElementById('inv-list');

const actionsEl = document.getElementById('inv-actions');
const btnPrint = document.getElementById('btn-print');
const btnDownloadPdf = document.getElementById('btn-download-pdf');
const placeholderEl = document.getElementById('inv-placeholder');
const sheetEl = document.getElementById('inv-sheet');

const sheetRestNameEl = document.getElementById('sheet-rest-name');
const sheetRestAddrEl = document.getElementById('sheet-rest-addr');
const sheetRestGstinEl = document.getElementById('sheet-rest-gstin');
const sheetInvNumEl = document.getElementById('sheet-inv-number');
const sheetDateEl = document.getElementById('sheet-date');
const sheetOrderNumEl = document.getElementById('sheet-order-number');
const sheetTableEl = document.getElementById('sheet-table');
const sheetCustomerEl = document.getElementById('sheet-customer');
const sheetCashierEl = document.getElementById('sheet-cashier');
const sheetMethodEl = document.getElementById('sheet-method');
const sheetStatusEl = document.getElementById('sheet-status');
const sheetItemsBodyEl = document.getElementById('sheet-items-body');
const sheetSubtotalEl = document.getElementById('sheet-subtotal');
const sheetCgstRateEl = document.getElementById('sheet-cgst-rate');
const sheetCgstEl = document.getElementById('sheet-cgst');
const sheetSgstRateEl = document.getElementById('sheet-sgst-rate');
const sheetSgstEl = document.getElementById('sheet-sgst');
const sheetDiscountEl = document.getElementById('sheet-discount');
const sheetGrandTotalEl = document.getElementById('sheet-grand-total');

let allInvoices = [];
let selectedInvoiceId = null;
let searchQuery = '';

function renderList() {
  const filtered = allInvoices.filter((inv) => {
    if (!searchQuery) return true;
    return (
      String(inv.invoice_number || '').toLowerCase().includes(searchQuery) ||
      String(inv.order_number || '').toLowerCase().includes(searchQuery) ||
      String(inv.table_number || '').toLowerCase().includes(searchQuery)
    );
  });

  if (filtered.length === 0) {
    listEl.innerHTML = '';
    emptyEl.hidden = false;
    return;
  }

  emptyEl.hidden = true;
  listEl.innerHTML = filtered
    .map((inv) => {
      const cls = inv.id === selectedInvoiceId ? 'selected' : '';
      return `
        <div class="inv-card ${cls}" data-invoice-id="${inv.id}">
          <div>
            <div class="inv-card-title">${escapeHtml(inv.invoice_number)}</div>
            <div class="inv-card-sub">Order #${escapeHtml(inv.order_number)} • Table ${escapeHtml(inv.table_number || '-')}</div>
          </div>
          <div style="text-align:right;">
            <strong>${escapeHtml(formatPrice(inv.grand_total))}</strong>
            <div class="inv-card-sub">${escapeHtml(inv.payment_method || '-')}</div>
          </div>
        </div>
      `;
    })
    .join('');
}

function renderSelectedInvoice(inv) {
  if (!inv) {
    placeholderEl.hidden = false;
    sheetEl.hidden = true;
    actionsEl.hidden = true;
    return;
  }

  placeholderEl.hidden = true;
  sheetEl.hidden = false;
  actionsEl.hidden = false;

  sheetRestNameEl.textContent = inv.restaurant_name || 'SmartDine Restaurant';
  sheetRestAddrEl.textContent = inv.restaurant_address || '';
  sheetRestGstinEl.textContent = inv.restaurant_gstin ? `GSTIN: ${inv.restaurant_gstin}` : '';
  sheetInvNumEl.textContent = inv.invoice_number;
  sheetDateEl.textContent = formatDateTime(inv.created_at);
  sheetOrderNumEl.textContent = inv.order_number;
  sheetTableEl.textContent = inv.table_number || '-';
  sheetCustomerEl.textContent = inv.customer_name || 'Walk-in Guest';
  sheetCashierEl.textContent = inv.cashier_name || '-';
  sheetMethodEl.textContent = inv.payment_method || '-';
  sheetStatusEl.textContent = inv.payment_status || inv.status;

  sheetItemsBodyEl.innerHTML = (inv.items || [])
    .map(
      (item) => `
      <tr>
        <td>${escapeHtml(item.item_name)}</td>
        <td class="num">${escapeHtml(item.quantity)}</td>
        <td class="num">${escapeHtml(formatPrice(item.unit_price))}</td>
        <td class="num">${escapeHtml(formatPrice(item.subtotal))}</td>
      </tr>
    `
    )
    .join('');

  sheetSubtotalEl.textContent = formatPrice(inv.subtotal);
  sheetCgstRateEl.textContent = String(inv.cgst_rate || '2.50');
  sheetCgstEl.textContent = formatPrice(inv.cgst_amount);
  sheetSgstRateEl.textContent = String(inv.sgst_rate || '2.50');
  sheetSgstEl.textContent = formatPrice(inv.sgst_amount);
  sheetDiscountEl.textContent = formatPrice(inv.discount_amount);
  sheetGrandTotalEl.textContent = formatPrice(inv.grand_total);
}

async function selectInvoice(invoiceId) {
  selectedInvoiceId = invoiceId;
  renderList();
  try {
    const detail = await apiRequest(`/cashier/invoices/${invoiceId}`);
    renderSelectedInvoice(detail);
  } catch (err) {
    showToast(err.message || 'Failed to load invoice details', 'error');
  }
}

async function loadInvoices() {
  loadingEl.hidden = false;
  errorEl.hidden = true;
  try {
    const data = await apiRequest('/cashier/invoices');
    allInvoices = Array.isArray(data) ? data : [];
    renderList();

    const params = new URLSearchParams(window.location.search);
    const initialId = Number(params.get('id'));
    if (initialId && allInvoices.some((i) => i.id === initialId)) {
      await selectInvoice(initialId);
    } else if (allInvoices.length > 0 && !selectedInvoiceId) {
      await selectInvoice(allInvoices[0].id);
    }
  } catch (err) {
    errorEl.textContent = err.message || 'Failed to load invoices.';
    errorEl.hidden = false;
  } finally {
    loadingEl.hidden = true;
  }
}

async function downloadSelectedPdf() {
  if (!selectedInvoiceId) return;
  const inv = allInvoices.find((i) => i.id === selectedInvoiceId);
  btnDownloadPdf.disabled = true;
  try {
    const blob = await apiRequest(`/cashier/invoices/${selectedInvoiceId}/download`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `invoice_${inv ? inv.invoice_number : selectedInvoiceId}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (err) {
    showToast(err.message || 'PDF download failed', 'error');
  } finally {
    btnDownloadPdf.disabled = false;
  }
}

if (currentUser) {
  userDisplayNameEl.textContent = currentUser.full_name || currentUser.email;
  btnLogout.addEventListener('click', logout);

  searchInputEl.addEventListener('input', (e) => {
    searchQuery = e.target.value.trim().toLowerCase();
    renderList();
  });

  listEl.addEventListener('click', (e) => {
    const card = e.target.closest('.inv-card[data-invoice-id]');
    if (!card) return;
    selectInvoice(Number(card.getAttribute('data-invoice-id')));
  });

  btnPrint.addEventListener('click', () => {
    window.print();
  });

  btnDownloadPdf.addEventListener('click', downloadSelectedPdf);

  loadInvoices();
}
