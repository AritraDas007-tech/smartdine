/**
 * SmartDine AI - Cashier & Billing Frontend
 */
import { apiRequest } from '../shared/api.js';
import { requireAuth, logout } from '../shared/auth.js';
import { escapeHtml, formatDateTime, formatPrice, setupModalHandlers, showToast } from '../shared/utils.js';
import { createWebSocketClient } from '../shared/websocket.js';

const currentUser = requireAuth(['cashier', 'manager', 'owner']);

const wsStatusPillEl = document.getElementById('ws-status-pill');
const userDisplayNameEl = document.getElementById('user-display-name');
const userRoleBadgeEl = document.getElementById('user-role-badge');
const dashboardLinkEl = document.getElementById('dashboard-link');
const btnLogout = document.getElementById('btn-logout');
const errorBannerEl = document.getElementById('cashier-error');

const statPendingEl = document.getElementById('stat-pending-bills');
const statPaidEl = document.getElementById('stat-paid-today');
const statRevenueEl = document.getElementById('stat-revenue-today');
const statCompletedEl = document.getElementById('stat-completed-orders');

const filterChips = document.querySelectorAll('.filter-chip[data-status-filter]');
const ordersLoadingEl = document.getElementById('orders-loading');
const ordersEmptyEl = document.getElementById('orders-empty');
const ordersListEl = document.getElementById('orders-list');

const billPlaceholderEl = document.getElementById('bill-placeholder');
const billDetailEl = document.getElementById('bill-detail');
const billOrderNumberEl = document.getElementById('bill-order-number');
const billTableNumberEl = document.getElementById('bill-table-number');
const billCustomerNameEl = document.getElementById('bill-customer-name');
const billOrderStatusEl = document.getElementById('bill-order-status');
const billItemsBodyEl = document.getElementById('bill-items-body');
const discountInputEl = document.getElementById('discount-input');
const billSubtotalEl = document.getElementById('bill-subtotal');
const billGstEl = document.getElementById('bill-gst');
const billDiscountEl = document.getElementById('bill-discount');
const billGrandTotalEl = document.getElementById('bill-grand-total');
const billActionButtonsEl = document.getElementById('bill-action-buttons');
const billCompletedActionsEl = document.getElementById('bill-completed-actions');
const btnGenerateBill = document.getElementById('btn-generate-bill');
const btnCompleteOrder = document.getElementById('btn-complete-order');
const btnViewInvoice = document.getElementById('btn-view-invoice');

const invoicesEmptyEl = document.getElementById('invoices-empty');
const invoicesListEl = document.getElementById('invoices-list');
const invoiceModalEl = document.getElementById('invoice-modal');
const invoiceModalBodyEl = document.getElementById('invoice-modal-body');

let allOrders = [];
let allInvoices = [];
let activeFilter = 'SERVED';
let selectedOrderId = null;
let selectedPaymentMethod = 'CASH';
let wsClient = null;

function initHeader() {
  if (!currentUser) return;
  userDisplayNameEl.textContent = currentUser.full_name || currentUser.email;
  userRoleBadgeEl.textContent = (currentUser.role || 'cashier').toUpperCase();

  if (currentUser.role === 'manager' || currentUser.role === 'owner') {
    dashboardLinkEl.hidden = false;
  }

  btnLogout.addEventListener('click', () => {
    if (wsClient) wsClient.disconnect();
    logout();
  });
}

function showError(msg) {
  errorBannerEl.textContent = msg;
  errorBannerEl.hidden = false;
}

function clearError() {
  errorBannerEl.textContent = '';
  errorBannerEl.hidden = true;
}

function setWsStatus(state, label) {
  wsStatusPillEl.classList.remove('ws-connected', 'ws-connecting', 'ws-disconnected');
  wsStatusPillEl.classList.add(`ws-${state}`);
  wsStatusPillEl.textContent = label;
}

async function fetchDashboard() {
  try {
    const stats = await apiRequest('/cashier/dashboard');
    statPendingEl.textContent = String(stats.pending_bills ?? 0);
    statPaidEl.textContent = String(stats.paid_today ?? 0);
    statRevenueEl.textContent = formatPrice(stats.revenue_today ?? 0);
    statCompletedEl.textContent = String(stats.completed_orders ?? 0);
  } catch (err) {
    showError(err.message || 'Failed to load dashboard stats.');
  }
}

function renderOrdersList() {
  const filtered = allOrders.filter(
    (o) => activeFilter === 'ALL' || o.status === activeFilter
  );

  if (filtered.length === 0) {
    ordersListEl.innerHTML = '';
    ordersEmptyEl.hidden = false;
    return;
  }

  ordersEmptyEl.hidden = true;
  ordersListEl.innerHTML = filtered
    .map((order) => {
      const isSelected = order.id === selectedOrderId ? 'selected' : '';
      const tableText = order.table_number ? `Table ${escapeHtml(order.table_number)}` : 'Table -';
      const badgeCls = order.status === 'COMPLETED' ? 'badge-success' : 'badge-pending';
      return `
        <div class="order-row-card ${isSelected}" data-select-order-id="${order.id}">
          <div>
            <div class="order-row-title">#${escapeHtml(order.order_number)}</div>
            <div class="order-row-sub">${tableText} • ${escapeHtml(order.customer_name || 'Walk-in Guest')}</div>
          </div>
          <div class="order-row-right">
            <strong>${escapeHtml(formatPrice(order.total_amount))}</strong>
            <span class="badge ${badgeCls}">${escapeHtml(order.status)}</span>
          </div>
        </div>
      `;
    })
    .join('');
}

function updateTotalsPreview(order) {
  const subtotal = Number(order.subtotal) || 0;
  const gst = Number(order.tax_amount) || 0;
  const discount = Math.max(0, Number(discountInputEl.value) || 0);
  const grandTotal = Math.max(0, subtotal + gst - discount);

  billSubtotalEl.textContent = formatPrice(subtotal);
  billGstEl.textContent = formatPrice(gst);
  billDiscountEl.textContent = formatPrice(discount);
  billGrandTotalEl.textContent = formatPrice(grandTotal);
}

function renderSelectedOrder() {
  const order = allOrders.find((o) => o.id === selectedOrderId);
  if (!order) {
    billPlaceholderEl.hidden = false;
    billDetailEl.hidden = true;
    return;
  }

  billPlaceholderEl.hidden = true;
  billDetailEl.hidden = false;

  billOrderNumberEl.textContent = `#${order.order_number}`;
  billTableNumberEl.textContent = order.table_number || '-';
  billCustomerNameEl.textContent = order.customer_name || 'Walk-in Guest';
  billOrderStatusEl.textContent = order.status;
  billOrderStatusEl.className = `badge ${order.status === 'COMPLETED' ? 'badge-success' : 'badge-pending'}`;

  billItemsBodyEl.innerHTML = (order.items || [])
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

  discountInputEl.value = Number(order.discount_amount || 0).toFixed(2);
  discountInputEl.disabled = order.status !== 'SERVED';
  updateTotalsPreview(order);

  const isServed = order.status === 'SERVED';
  billActionButtonsEl.hidden = !isServed;
  billCompletedActionsEl.hidden = isServed || !order.invoice;
}

function openInvoiceModal(invoice) {
  if (!invoice) return;

  const itemsHtml = (invoice.items || [])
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

  const totalGst = Number(invoice.cgst_amount || 0) + Number(invoice.sgst_amount || 0);
  invoiceModalBodyEl.innerHTML = `
    <div class="invoice-row"><span>Invoice Number</span><strong>${escapeHtml(invoice.invoice_number)}</strong></div>
    <div class="invoice-row"><span>Restaurant</span><strong>${escapeHtml(invoice.restaurant_name)}</strong></div>
    <div class="invoice-row"><span>Table</span><strong>${escapeHtml(invoice.table_number || '-')}</strong></div>
    <div class="invoice-row"><span>Date</span><span>${escapeHtml(formatDateTime(invoice.created_at))}</span></div>
    <div class="invoice-row"><span>Payment Method</span><strong>${escapeHtml(invoice.payment_method || '-')}</strong></div>
    <div class="invoice-row"><span>Payment Status</span><span class="badge badge-success">${escapeHtml(invoice.payment_status || invoice.status)}</span></div>

    <div class="table-scroll">
      <table class="bill-table">
        <thead>
          <tr><th>Item</th><th class="num">Qty</th><th class="num">Price</th><th class="num">Subtotal</th></tr>
        </thead>
        <tbody>${itemsHtml}</tbody>
      </table>
    </div>

    <div class="totals-box">
      <div class="total-line"><span>Subtotal</span><span>${escapeHtml(formatPrice(invoice.subtotal))}</span></div>
      <div class="total-line"><span>GST (CGST ${escapeHtml(invoice.cgst_rate)}% + SGST ${escapeHtml(invoice.sgst_rate)}%)</span><span>${escapeHtml(formatPrice(totalGst))}</span></div>
      <div class="total-line"><span>Discount</span><span>${escapeHtml(formatPrice(invoice.discount_amount))}</span></div>
      <div class="total-line grand"><span>Total</span><strong>${escapeHtml(formatPrice(invoice.grand_total))}</strong></div>
    </div>
  `;
  invoiceModalEl.hidden = false;
}

function renderInvoicesList() {
  if (allInvoices.length === 0) {
    invoicesListEl.innerHTML = '';
    invoicesEmptyEl.hidden = false;
    return;
  }
  invoicesEmptyEl.hidden = true;
  invoicesListEl.innerHTML = allInvoices
    .map(
      (inv) => `
      <article class="invoice-card">
        <div>
          <div class="order-row-title">${escapeHtml(inv.invoice_number)}</div>
          <div class="order-row-sub">Order #${escapeHtml(inv.order_number)} • Table ${escapeHtml(inv.table_number || '-')} • ${escapeHtml(inv.payment_method || '-')}</div>
        </div>
        <div class="order-row-right">
          <strong>${escapeHtml(formatPrice(inv.grand_total))}</strong>
          <button type="button" class="btn btn-outline btn-sm" data-view-invoice-id="${inv.id}">View</button>
        </div>
      </article>
    `
    )
    .join('');
}

async function fetchOrders(showLoading = false) {
  if (showLoading) ordersLoadingEl.hidden = false;
  try {
    const orders = await apiRequest('/cashier/orders');
    allOrders = Array.isArray(orders) ? orders : [];
    clearError();
    renderOrdersList();
    renderSelectedOrder();
  } catch (err) {
    showError(err.message || 'Failed to load orders.');
  } finally {
    ordersLoadingEl.hidden = true;
  }
}

async function fetchInvoices() {
  try {
    const invoices = await apiRequest('/cashier/invoices');
    allInvoices = Array.isArray(invoices) ? invoices : [];
    renderInvoicesList();
  } catch (err) {
    showError(err.message || 'Failed to load invoices.');
  }
}

async function refreshAll(showLoading = false) {
  await Promise.all([fetchDashboard(), fetchOrders(showLoading), fetchInvoices()]);
}

async function handleGenerateBill() {
  if (!selectedOrderId) return;
  const discount = Math.max(0, Number(discountInputEl.value) || 0).toFixed(2);
  try {
    const bill = await apiRequest(`/cashier/orders/${selectedOrderId}/generate-bill`, {
      method: 'POST',
      body: JSON.stringify({ discount_amount: discount }),
    });
    showToast(`Bill generated for #${bill.order_number} (Total: ${formatPrice(bill.grand_total)})`, 'success');
    await refreshAll(false);
  } catch (err) {
    showToast(err.message || 'Could not generate bill.', 'error');
  }
}

async function handlePayment(method) {
  if (!selectedOrderId) return;
  selectedPaymentMethod = method;
  const discount = Math.max(0, Number(discountInputEl.value) || 0).toFixed(2);

  try {
    const res = await apiRequest(`/cashier/orders/${selectedOrderId}/payment`, {
      method: 'POST',
      body: JSON.stringify({ method, discount_amount: discount }),
    });
    showToast(res.message || 'Payment received & order completed', 'success');
    await refreshAll(false);
    if (res.invoice) {
      openInvoiceModal(res.invoice);
    }
  } catch (err) {
    showToast(err.message || 'Payment failed.', 'error');
  }
}

function attachListeners() {
  filterChips.forEach((chip) => {
    chip.addEventListener('click', () => {
      activeFilter = chip.getAttribute('data-status-filter') || 'SERVED';
      filterChips.forEach((c) => c.classList.toggle('active', c === chip));
      renderOrdersList();
    });
  });

  ordersListEl.addEventListener('click', (e) => {
    const card = e.target.closest('[data-select-order-id]');
    if (!card) return;
    selectedOrderId = Number(card.getAttribute('data-select-order-id'));
    renderOrdersList();
    renderSelectedOrder();
  });

  discountInputEl.addEventListener('input', () => {
    const order = allOrders.find((o) => o.id === selectedOrderId);
    if (order) updateTotalsPreview(order);
  });

  btnGenerateBill.addEventListener('click', handleGenerateBill);

  document.querySelectorAll('[data-pay-method]').forEach((btn) => {
    btn.addEventListener('click', () => {
      handlePayment(btn.getAttribute('data-pay-method'));
    });
  });

  btnCompleteOrder.addEventListener('click', () => {
    handlePayment(selectedPaymentMethod);
  });

  btnViewInvoice.addEventListener('click', () => {
    const order = allOrders.find((o) => o.id === selectedOrderId);
    if (order && order.invoice) openInvoiceModal(order.invoice);
  });

  invoicesListEl.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-view-invoice-id]');
    if (!btn) return;
    const invId = Number(btn.getAttribute('data-view-invoice-id'));
    const inv = allInvoices.find((i) => i.id === invId);
    if (inv) openInvoiceModal(inv);
  });
}

function initWebSocket() {
  wsClient = createWebSocketClient('/ws/admin', {
    authMode: 'staff',
    onOpen: () => setWsStatus('connected', 'Live'),
    onClose: () => setWsStatus('disconnected', 'Reconnecting...'),
    onError: () => setWsStatus('disconnected', 'Offline'),
  });

  wsClient.subscribe('order_served', () => refreshAll(false));
  wsClient.subscribe('bill_requested', (data) => {
    if (data && data.order_number) {
      showToast(`Bill requested for #${data.order_number}`, 'info');
    }
    refreshAll(false);
  });
  wsClient.subscribe('payment_completed', () => refreshAll(false));
  wsClient.subscribe('order_completed', () => refreshAll(false));
}

if (currentUser) {
  initHeader();
  setupModalHandlers();
  attachListeners();
  refreshAll(true);
  initWebSocket();
}
