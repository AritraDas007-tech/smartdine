/**
 * SmartDine AI - Waiter Portal (Vanilla ES6+ JS, WebSocket-driven)
 */
import { apiRequest } from '../shared/api.js';
import { requireAuth, logout } from '../shared/auth.js';
import { escapeHtml, formatDateTime, formatPrice, showToast } from '../shared/utils.js';
import { createWebSocketClient } from '../shared/websocket.js';

const currentUser = requireAuth(['waiter', 'manager', 'owner']);

const wsStatusPillEl = document.getElementById('ws-status-pill');
const userDisplayNameEl = document.getElementById('user-display-name');
const userRoleBadgeEl = document.getElementById('user-role-badge');
const dashboardLinkEl = document.getElementById('dashboard-link');
const btnLogout = document.getElementById('btn-logout');
const errorBannerEl = document.getElementById('waiter-error');

const statReadyEl = document.getElementById('stat-ready-orders');
const statOccupiedEl = document.getElementById('stat-occupied-tables');
const statPendingBillsEl = document.getElementById('stat-pending-bills');
const statServedTodayEl = document.getElementById('stat-served-today');

const searchInputEl = document.getElementById('order-search');
const tableFilterEl = document.getElementById('table-filter');
const filterChips = document.querySelectorAll('.filter-chip[data-status-filter]');

const ordersLoadingEl = document.getElementById('orders-loading');
const ordersEmptyEl = document.getElementById('orders-empty');
const ordersGridEl = document.getElementById('orders-grid');

const tablesLoadingEl = document.getElementById('tables-loading');
const tablesEmptyEl = document.getElementById('tables-empty');
const tablesGridEl = document.getElementById('tables-grid');

let allOrders = [];
let allTables = [];
let activeStatusFilter = 'READY';
let selectedTableFilter = '';
let searchQuery = '';
let wsClient = null;
const requestedBillOrderIds = new Set();

function initHeaderAndControls() {
  if (!currentUser) return;

  userDisplayNameEl.textContent = currentUser.full_name || currentUser.email;
  userRoleBadgeEl.textContent = (currentUser.role || 'waiter').toUpperCase();

  if (currentUser.role === 'manager' || currentUser.role === 'owner') {
    dashboardLinkEl.hidden = false;
  }

  btnLogout.addEventListener('click', () => {
    if (wsClient) wsClient.disconnect();
    logout();
  });

  searchInputEl.addEventListener('input', (e) => {
    searchQuery = e.target.value.trim().toLowerCase();
    renderOrders();
  });

  tableFilterEl.addEventListener('change', (e) => {
    selectedTableFilter = e.target.value;
    renderOrders();
  });

  filterChips.forEach((chip) => {
    chip.addEventListener('click', () => {
      activeStatusFilter = chip.getAttribute('data-status-filter') || 'READY';
      filterChips.forEach((c) => c.classList.toggle('active', c === chip));
      renderOrders();
    });
  });
}

function showError(message) {
  errorBannerEl.textContent = message;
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

function isSameLocalDay(dateStr) {
  if (!dateStr) return false;
  const d = new Date(dateStr);
  const now = new Date();
  return (
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate()
  );
}

function updateSummaryCards() {
  const readyCount = allOrders.filter((o) => o.status === 'READY').length;
  const occupiedCount = allTables.filter(
    (t) => t.status === 'occupied' || t.has_active_session
  ).length;
  const pendingBillsCount = allOrders.filter((o) => o.status === 'SERVED').length;
  const servedTodayCount = allOrders.filter(
    (o) => o.status === 'SERVED' && isSameLocalDay(o.updated_at || o.created_at)
  ).length;

  statReadyEl.textContent = String(readyCount);
  statOccupiedEl.textContent = String(occupiedCount);
  statPendingBillsEl.textContent = String(pendingBillsCount);
  statServedTodayEl.textContent = String(servedTodayCount);
}

function populateTableFilterOptions() {
  const previous = tableFilterEl.value;
  const optionsHtml = ['<option value="">All Tables</option>']
    .concat(
      allTables.map(
        (t) =>
          `<option value="${escapeHtml(t.table_number)}">Table ${escapeHtml(t.table_number)}</option>`
      )
    )
    .join('');

  tableFilterEl.innerHTML = optionsHtml;
  if (previous && allTables.some((t) => t.table_number === previous)) {
    tableFilterEl.value = previous;
  }
}

function renderOrderCard(order) {
  const tableLabel = order.table_number ? `Table ${escapeHtml(order.table_number)}` : 'Table -';
  const customerLabel = order.customer_name ? escapeHtml(order.customer_name) : 'Walk-in Guest';
  const statusClass = order.status === 'READY' ? 'status-ready' : 'status-served';

  const itemsHtml = (order.items || [])
    .map(
      (item) => `
      <li class="order-item-row">
        <span>
          <span class="item-qty">${escapeHtml(item.quantity)}x</span>
          <span>${escapeHtml(item.item_name)}</span>
        </span>
        <span>${escapeHtml(formatPrice(item.subtotal))}</span>
      </li>
    `
    )
    .join('');

  let actionHtml = '';
  if (order.status === 'READY') {
    actionHtml = `<button class="btn btn-serve" type="button" data-action="serve" data-order-id="${order.id}">Mark Served</button>`;
  } else if (order.status === 'SERVED') {
    const requested = requestedBillOrderIds.has(order.id);
    actionHtml = `<button class="btn btn-bill" type="button" data-action="bill" data-order-id="${order.id}" ${
      requested ? 'disabled' : ''
    }>${requested ? 'Bill Requested' : 'Request Bill'}</button>`;
  }

  return `
    <article class="order-card" data-order-id="${order.id}">
      <div class="order-card-top">
        <div>
          <div class="order-number">#${escapeHtml(order.order_number)}</div>
          <div class="order-meta">${customerLabel} • ${escapeHtml(formatDateTime(order.created_at))}</div>
        </div>
        <div class="order-badges">
          <span class="table-pill">${tableLabel}</span>
          <span class="badge ${statusClass}">${escapeHtml(order.status)}</span>
        </div>
      </div>

      <ul class="order-items">
        ${itemsHtml}
      </ul>

      <div class="order-total-row">
        <span>Total</span>
        <span>${escapeHtml(formatPrice(order.total_amount))}</span>
      </div>

      <div class="order-actions">
        ${actionHtml}
      </div>
    </article>
  `;
}

function renderOrders() {
  const filtered = allOrders.filter((order) => {
    const statusOk = activeStatusFilter === 'ALL' || order.status === activeStatusFilter;
    const tableOk = !selectedTableFilter || order.table_number === selectedTableFilter;
    const orderNum = String(order.order_number || '').toLowerCase();
    const tableNum = String(order.table_number || '').toLowerCase();
    const searchOk = !searchQuery || orderNum.includes(searchQuery) || tableNum.includes(searchQuery);
    return statusOk && tableOk && searchOk;
  });

  if (filtered.length === 0) {
    ordersGridEl.innerHTML = '';
    ordersEmptyEl.hidden = false;
    return;
  }

  ordersEmptyEl.hidden = true;
  ordersGridEl.innerHTML = filtered.map(renderOrderCard).join('');
}

function renderTableCard(table) {
  const sessionText = table.has_active_session
    ? `Active${table.customer_name ? ` (${escapeHtml(table.customer_name)})` : ''}`
    : 'No active session';

  const statuses = ['available', 'occupied', 'reserved', 'inactive'];
  const optionsHtml = statuses
    .map(
      (st) =>
        `<option value="${st}" ${table.status === st ? 'selected' : ''}>${
          st.charAt(0).toUpperCase() + st.slice(1)
        }</option>`
    )
    .join('');

  return `
    <article class="table-card" data-table-id="${table.id}">
      <div class="table-card-header">
        <span class="table-title">Table ${escapeHtml(table.table_number)}</span>
        <span class="badge ${table.status === 'available' ? 'badge-success' : 'badge-pending'}">${escapeHtml(
    table.status
  )}</span>
      </div>
      <div class="table-details">
        <span>Capacity: <strong>${escapeHtml(table.capacity)}</strong></span>
        <span class="${table.has_active_session ? 'session-active' : ''}">Session: ${sessionText}</span>
      </div>
      <div class="table-status-control">
        <label for="table-status-${table.id}">Status:</label>
        <select id="table-status-${table.id}" class="control-select" data-table-status-select="${table.id}">
          ${optionsHtml}
        </select>
      </div>
    </article>
  `;
}

function renderTables() {
  if (allTables.length === 0) {
    tablesGridEl.innerHTML = '';
    tablesEmptyEl.hidden = false;
    return;
  }
  tablesEmptyEl.hidden = true;
  tablesGridEl.innerHTML = allTables.map(renderTableCard).join('');
}

async function fetchOrders(showLoading = false) {
  if (showLoading) ordersLoadingEl.hidden = false;
  try {
    const orders = await apiRequest('/waiter/orders');
    allOrders = Array.isArray(orders) ? orders : [];
    clearError();
    renderOrders();
    updateSummaryCards();
  } catch (err) {
    const msg = err.message || 'Failed to load waiter orders.';
    showError(msg);
    showToast(msg, 'error');
  } finally {
    ordersLoadingEl.hidden = true;
  }
}

async function fetchTables(showLoading = false) {
  if (showLoading) tablesLoadingEl.hidden = false;
  try {
    const tables = await apiRequest('/waiter/tables');
    allTables = Array.isArray(tables) ? tables : [];
    clearError();
    populateTableFilterOptions();
    renderTables();
    updateSummaryCards();
  } catch (err) {
    const msg = err.message || 'Failed to load tables.';
    showError(msg);
    showToast(msg, 'error');
  } finally {
    tablesLoadingEl.hidden = true;
  }
}

async function handleOrderAction(orderId, action, buttonEl) {
  const defaultLabel = buttonEl.textContent;
  buttonEl.disabled = true;
  buttonEl.textContent = 'Processing...';

  try {
    if (action === 'serve') {
      const updated = await apiRequest(`/waiter/orders/${orderId}/served`, {
        method: 'PATCH',
      });
      showToast(`Order #${updated.order_number} marked as SERVED`, 'success');
      await fetchOrders(false);
    } else if (action === 'bill') {
      const res = await apiRequest(`/waiter/request-bill/${orderId}`, {
        method: 'POST',
      });
      requestedBillOrderIds.add(Number(orderId));
      showToast(res.message || 'Bill requested', 'success');
      renderOrders();
    }
  } catch (err) {
    const msg = err.message || 'Failed to process order action.';
    showError(msg);
    showToast(msg, 'error');
    buttonEl.disabled = false;
    buttonEl.textContent = defaultLabel;
  }
}

async function handleTableStatusChange(tableId, newStatus, selectEl) {
  selectEl.disabled = true;
  try {
    const updated = await apiRequest(`/waiter/tables/${tableId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status: newStatus }),
    });
    showToast(`Table ${updated.table_number} updated to ${updated.status}`, 'success');
    await fetchTables(false);
  } catch (err) {
    const msg = err.message || 'Failed to update table status.';
    showError(msg);
    showToast(msg, 'error');
  } finally {
    selectEl.disabled = false;
  }
}

function attachEventListeners() {
  ordersGridEl.addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-action][data-order-id]');
    if (!btn || btn.disabled) return;
    handleOrderAction(btn.getAttribute('data-order-id'), btn.getAttribute('data-action'), btn);
  });

  tablesGridEl.addEventListener('change', (e) => {
    const select = e.target.closest('select[data-table-status-select]');
    if (!select) return;
    handleTableStatusChange(select.getAttribute('data-table-status-select'), select.value, select);
  });
}

function initWebSocket() {
  setWsStatus('connecting', 'Connecting...');
  wsClient = createWebSocketClient('/ws/waiter', {
    authMode: 'staff',
    onOpen: () => setWsStatus('connected', 'Live'),
    onClose: () => setWsStatus('disconnected', 'Reconnecting...'),
    onError: () => setWsStatus('disconnected', 'Offline'),
  });

  wsClient.subscribe('order_ready', (orderData) => {
    const label = orderData && orderData.order_number ? `#${orderData.order_number}` : 'New order';
    showToast(`${label} is READY to serve!`, 'info');
    fetchOrders(false);
  });

  wsClient.subscribe('order_served', () => {
    fetchOrders(false);
  });

  wsClient.subscribe('bill_requested', () => {
    fetchOrders(false);
  });
}

if (currentUser) {
  initHeaderAndControls();
  attachEventListeners();
  fetchOrders(true);
  fetchTables(true);
  initWebSocket();
}
