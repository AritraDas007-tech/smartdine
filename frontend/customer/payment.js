import { publicRequest } from '../shared/api.js';
import { escapeHtml, formatDateTime, formatPrice, showToast } from '../shared/utils.js';
import { createWebSocketClient } from '../shared/websocket.js';

const errorEl = document.getElementById('payment-error');
const loadingEl = document.getElementById('payment-loading');
const paidBannerEl = document.getElementById('paid-banner');
const pendingBannerEl = document.getElementById('pending-banner');
const tableInfoEl = document.getElementById('bill-table-info');
const summaryCardEl = document.getElementById('invoice-summary-card');
const invoiceMetaEl = document.getElementById('invoice-meta');
const invOrderIdEl = document.getElementById('inv-order-id');
const invNumberEl = document.getElementById('inv-number');
const invMethodEl = document.getElementById('inv-method');
const invDateEl = document.getElementById('inv-date');
const invAmountPaidEl = document.getElementById('inv-amount-paid');
const billOrdersEl = document.getElementById('bill-orders');
const grandTotalEl = document.getElementById('bill-grand-total');
const continueReviewBtn = document.getElementById('btn-continue-review');

let wsClient = null;
let pollTimerId = null;

function renderBill(details) {
  const activeOrders = details.filter((o) => o.status !== 'CANCELLED');

  if (activeOrders.length === 0) {
    pendingBannerEl.hidden = false;
    paidBannerEl.hidden = true;
    summaryCardEl.hidden = false;
    invoiceMetaEl.hidden = true;
    continueReviewBtn.hidden = true;
    billOrdersEl.innerHTML = '<div class="bill-row"><span>No active orders in this session.</span><span>₹0.00</span></div>';
    grandTotalEl.textContent = '₹0.00';
    return;
  }

  let grandTotal = 0;
  let paidTotal = 0;
  billOrdersEl.innerHTML = activeOrders
    .map((o) => {
      const amt = Number(o.total) || 0;
      grandTotal += amt;
      if (o.status === 'COMPLETED' || o.payment_status === 'PAID' || o.payment_status === 'SUCCESSFUL') {
        paidTotal += amt;
      }
      const label = o.order_number ? `#${o.order_number}` : `Order #${o.order_id}`;
      return `
        <div class="bill-row">
          <span>${escapeHtml(label)} (${escapeHtml(o.status)})</span>
          <span>${escapeHtml(formatPrice(o.total))}</span>
        </div>
      `;
    })
    .join('');

  grandTotalEl.textContent = formatPrice(grandTotal);
  summaryCardEl.hidden = false;

  const completedOrder = activeOrders.find(
    (o) => o.status === 'COMPLETED' || o.payment_status === 'PAID' || o.payment_status === 'SUCCESSFUL'
  );

  if (completedOrder) {
    paidBannerEl.hidden = false;
    pendingBannerEl.hidden = true;
    invoiceMetaEl.hidden = false;

    invOrderIdEl.textContent = completedOrder.order_number
      ? `#${completedOrder.order_number} (ID: ${completedOrder.order_id})`
      : `#${completedOrder.order_id}`;
    invNumberEl.textContent = completedOrder.invoice_number || '-';
    invMethodEl.textContent = completedOrder.payment_method || 'PAID';
    invDateEl.textContent = formatDateTime(completedOrder.paid_at || completedOrder.created_at);
    invAmountPaidEl.textContent = formatPrice(paidTotal || completedOrder.total);

    continueReviewBtn.href = `/customer/review/index.html?order_id=${completedOrder.order_id}`;
    continueReviewBtn.hidden = false;
  } else {
    paidBannerEl.hidden = true;
    pendingBannerEl.hidden = false;
    invoiceMetaEl.hidden = true;
    continueReviewBtn.hidden = true;
  }
}

async function loadBill(showLoading = false) {
  if (showLoading) loadingEl.hidden = false;
  try {
    const summaries = await publicRequest('/public/orders');
    errorEl.hidden = true;
    const list = Array.isArray(summaries) ? summaries : [];
    const details = await Promise.all(
      list.map((s) => publicRequest(`/public/orders/${s.order_id}`))
    );
    renderBill(details);
  } catch (err) {
    if (err.status === 401) {
      window.location.href = 'index.html';
      return;
    }
    errorEl.textContent = err.message || 'Failed to load bill summary.';
    errorEl.hidden = false;
  } finally {
    loadingEl.hidden = true;
  }
}

function initRealtime() {
  wsClient = createWebSocketClient('/ws/customer', { authMode: 'customer' });
  wsClient.subscribe('payment_completed', () => {
    showToast('Payment received!', 'success');
    loadBill(false);
  });
  wsClient.subscribe('order_completed', () => loadBill(false));

  pollTimerId = window.setInterval(() => loadBill(false), 5000);
}

window.addEventListener('beforeunload', () => {
  if (pollTimerId !== null) window.clearInterval(pollTimerId);
  if (wsClient) wsClient.disconnect();
});

if (!localStorage.getItem('smartdine_session_token')) {
  window.location.href = 'index.html';
} else {
  try {
    const meta = JSON.parse(localStorage.getItem('smartdine_session_meta') || '{}');
    tableInfoEl.textContent = `${meta.restaurant_name || 'Restaurant'} • Table ${meta.table_number || '-'}`;
  } catch (_) {
    tableInfoEl.textContent = 'Active table session';
  }
  loadBill(true);
  initRealtime();
}
