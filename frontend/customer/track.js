import { publicRequest } from '../shared/api.js';
import { escapeHtml, formatDateTime, formatPrice, showToast } from '../shared/utils.js';
import { createWebSocketClient } from '../shared/websocket.js';

const POLL_MS = 5000;
const STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'READY', 'SERVED'];

const errorEl = document.getElementById('track-error');
const loadingEl = document.getElementById('track-loading');
const emptyEl = document.getElementById('track-empty');
const ordersListEl = document.getElementById('orders-list');

let pollTimerId = null;
let wsClient = null;
let hasLoadedOnce = false;

if (!localStorage.getItem('smartdine_session_token')) {
  window.location.href = 'index.html';
} else {
  fetchOrders(true);
  initRealtime();
}

function renderStatusSteps(status) {
  if (status === 'CANCELLED') {
    return '<div class="badge badge-error">Order Cancelled</div>';
  }
  const activeIdx = status === 'COMPLETED' ? STEPS.length - 1 : STEPS.indexOf(status);
  return `
    <div class="status-steps">
      ${STEPS.map((step, idx) => {
        let cls = 'step';
        if (idx < activeIdx) cls += ' done';
        else if (idx === activeIdx) cls += ' current';
        const label = step.charAt(0) + step.slice(1).toLowerCase();
        return `<div class="${cls}">${escapeHtml(label)}</div>`;
      }).join('')}
    </div>
  `;
}

function renderOrderCard(order) {
  const title = order.order_number ? `#${order.order_number}` : `Order #${order.order_id}`;
  const itemsHtml = (order.items || [])
    .map((item) => {
      const mods = (item.selected_modifiers || []).map((m) => m.name).filter(Boolean).join(', ');
      const modSuffix = mods ? ` (${mods})` : '';
      return `
        <li class="track-item-row">
          <span>${escapeHtml(item.quantity)}x ${escapeHtml(item.item_name)}${escapeHtml(modSuffix)}</span>
          <span>${escapeHtml(formatPrice(item.subtotal))}</span>
        </li>
      `;
    })
    .join('');

  const cancelBtnHtml =
    order.status === 'PLACED'
      ? `<button type="button" class="btn btn-danger btn-sm btn-cancel" data-cancel-id="${order.order_id}">Cancel Order</button>`
      : order.status === 'COMPLETED'
        ? `<a href="/customer/payment.html" class="btn btn-primary btn-sm">View Receipt &amp; Continue</a>`
        : '';

  return `
    <article class="card track-card">
      <div class="track-card-header">
        <div>
          <div class="order-title">${escapeHtml(title)}</div>
          <div class="order-time">Placed at ${escapeHtml(formatDateTime(order.created_at))}</div>
        </div>
        <span class="badge ${order.status === 'CANCELLED' ? 'badge-error' : 'badge-success'}">${escapeHtml(order.status)}</span>
      </div>

      ${renderStatusSteps(order.status)}

      <ul class="track-items">${itemsHtml}</ul>

      <div class="track-footer">
        <span class="track-total">Total: ${escapeHtml(formatPrice(order.total))}</span>
        ${cancelBtnHtml}
      </div>
    </article>
  `;
}

async function fetchOrders(showLoading = false) {
  if (showLoading && !hasLoadedOnce) loadingEl.hidden = false;

  try {
    const summaries = await publicRequest('/public/orders');
    errorEl.hidden = true;
    hasLoadedOnce = true;

    if (!Array.isArray(summaries) || summaries.length === 0) {
      ordersListEl.innerHTML = '';
      emptyEl.hidden = false;
      return;
    }

    emptyEl.hidden = true;
    const details = await Promise.all(
      summaries.map((s) => publicRequest(`/public/orders/${s.order_id}`))
    );
    ordersListEl.innerHTML = details.map(renderOrderCard).join('');
  } catch (err) {
    if (err.status === 401) {
      window.location.href = 'index.html';
      return;
    }
    errorEl.textContent = err.message || 'Could not load orders.';
    errorEl.hidden = false;
  } finally {
    loadingEl.hidden = true;
  }
}

ordersListEl.addEventListener('click', async (e) => {
  const btn = e.target.closest('button[data-cancel-id]');
  if (!btn || btn.disabled) return;
  const orderId = btn.getAttribute('data-cancel-id');
  btn.disabled = true;
  btn.textContent = 'Cancelling...';

  try {
    await publicRequest(`/public/orders/${orderId}`, { method: 'DELETE' });
    showToast('Order cancelled', 'info');
    await fetchOrders(false);
  } catch (err) {
    showToast(err.message || 'Could not cancel order', 'error');
    btn.disabled = false;
    btn.textContent = 'Cancel Order';
  }
});

function initRealtime() {
  wsClient = createWebSocketClient('/ws/customer', {
    authMode: 'customer',
  });
  wsClient.subscribe('order_status_changed', (data) => {
    if (data && data.status) {
      showToast(`Order status updated: ${data.status}`, 'info');
    }
    fetchOrders(false);
  });

  wsClient.subscribe('order_completed', () => {
    showToast('Payment completed! View your receipt.', 'success');
    fetchOrders(false);
  });

  wsClient.subscribe('payment_completed', () => {
    fetchOrders(false);
  });

  pollTimerId = window.setInterval(() => {
    fetchOrders(false);
  }, POLL_MS);
}

window.addEventListener('beforeunload', () => {
  if (pollTimerId !== null) window.clearInterval(pollTimerId);
  if (wsClient) wsClient.disconnect();
});
