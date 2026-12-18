/**
 * SmartDine AI - Kitchen Display System (Vanilla ES6+ JS)
 */
import { apiRequest } from '../shared/api.js';
import { requireAuth, logout } from '../shared/auth.js';
import { escapeHtml, formatDateTime, showToast } from '../shared/utils.js';

const AUTO_REFRESH_MS = 10000;
const TIMER_TICK_MS = 1000;
const STATUS_KEYS = ['PLACED', 'ACCEPTED', 'PREPARING', 'READY'];

const STATUS_BADGE_MAP = {
  PLACED: { label: 'Pending', cls: 'status-placed' },
  ACCEPTED: { label: 'Accepted', cls: 'status-accepted' },
  PREPARING: { label: 'Preparing', cls: 'status-preparing' },
  READY: { label: 'Ready', cls: 'status-ready' },
};

// Enforce chef or manager authentication
const currentUser = requireAuth(['chef', 'manager']);

const userDisplayNameEl = document.getElementById('user-display-name');
const userRoleBadgeEl = document.getElementById('user-role-badge');
const dashboardLinkEl = document.getElementById('dashboard-link');
const btnLogout = document.getElementById('btn-logout');
const btnRefresh = document.getElementById('btn-refresh');
const lastUpdatedEl = document.getElementById('last-updated');
const errorBannerEl = document.getElementById('kitchen-error');
const skeletonEl = document.getElementById('kitchen-skeleton');
const boardEl = document.getElementById('kitchen-board');
const emptyGlobalEl = document.getElementById('kitchen-empty-global');
const btnClearFilters = document.getElementById('btn-clear-filters');
const searchInputEl = document.getElementById('order-search');
const filterChips = document.querySelectorAll('.filter-chip[data-status-filter]');

const columnElements = {
  PLACED: document.querySelector('.kitchen-column[data-column-status="PLACED"]'),
  ACCEPTED: document.querySelector('.kitchen-column[data-column-status="ACCEPTED"]'),
  PREPARING: document.querySelector('.kitchen-column[data-column-status="PREPARING"]'),
  READY: document.querySelector('.kitchen-column[data-column-status="READY"]'),
};

const columnContainers = {
  PLACED: document.getElementById('list-placed'),
  ACCEPTED: document.getElementById('list-accepted'),
  PREPARING: document.getElementById('list-preparing'),
  READY: document.getElementById('list-ready'),
};

const countBadges = {
  PLACED: document.getElementById('count-placed'),
  ACCEPTED: document.getElementById('count-accepted'),
  PREPARING: document.getElementById('count-preparing'),
  READY: document.getElementById('count-ready'),
};

let allOrders = [];
let searchQuery = '';
let activeStatusFilter = 'ALL';
let isFetching = false;
let hasLoadedOnce = false;
let refreshTimerId = null;
let prepTimerId = null;

function initHeaderAndControls() {
  if (!currentUser) return;
  userDisplayNameEl.textContent = currentUser.full_name || currentUser.email;
  userRoleBadgeEl.textContent = (currentUser.role || 'staff').toUpperCase();

  if (currentUser.role === 'manager') {
    dashboardLinkEl.hidden = false;
  }

  btnLogout.addEventListener('click', () => {
    stopTimers();
    logout();
  });

  btnRefresh.addEventListener('click', () => {
    fetchOrders({ showSkeleton: false, notifySuccess: true });
  });

  searchInputEl.addEventListener('input', (e) => {
    searchQuery = e.target.value.trim().toLowerCase();
    applyFiltersAndRender();
  });

  filterChips.forEach((chip) => {
    chip.addEventListener('click', () => {
      activeStatusFilter = chip.getAttribute('data-status-filter') || 'ALL';
      filterChips.forEach((c) => c.classList.toggle('active', c === chip));
      applyFiltersAndRender();
    });
  });

  btnClearFilters.addEventListener('click', () => {
    searchQuery = '';
    searchInputEl.value = '';
    activeStatusFilter = 'ALL';
    filterChips.forEach((c) => c.classList.toggle('active', c.getAttribute('data-status-filter') === 'ALL'));
    applyFiltersAndRender();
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

function formatModifiers(selectedModifiers) {
  if (!Array.isArray(selectedModifiers) || selectedModifiers.length === 0) {
    return '';
  }
  return selectedModifiers
    .map((mod) => {
      if (typeof mod === 'string') return mod;
      if (mod && mod.name) return mod.group_name ? `${mod.group_name}: ${mod.name}` : mod.name;
      return '';
    })
    .filter(Boolean)
    .join(', ');
}

function formatElapsed(createdAtStr) {
  const createdMs = new Date(createdAtStr).getTime();
  if (Number.isNaN(createdMs)) {
    return { text: '00:00', levelClass: '' };
  }
  const diffSec = Math.max(0, Math.floor((Date.now() - createdMs) / 1000));
  const hours = Math.floor(diffSec / 3600);
  const mins = Math.floor((diffSec % 3600) / 60);
  const secs = diffSec % 60;

  const pad = (n) => String(n).padStart(2, '0');
  const text = hours > 0 ? `${hours}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`;

  let levelClass = '';
  if (diffSec >= 25 * 60) {
    levelClass = 'timer-urgent';
  } else if (diffSec >= 15 * 60) {
    levelClass = 'timer-warn';
  }
  return { text, levelClass };
}

function updateLiveTimers() {
  document.querySelectorAll('.prep-timer[data-created-at]').forEach((timerEl) => {
    const createdAt = timerEl.getAttribute('data-created-at');
    const { text, levelClass } = formatElapsed(createdAt);
    timerEl.classList.remove('timer-warn', 'timer-urgent');
    if (levelClass) timerEl.classList.add(levelClass);
    const valEl = timerEl.querySelector('.timer-value');
    if (valEl) valEl.textContent = text;
  });
}

function buildActionControlHtml(order) {
  switch (order.status) {
    case 'PLACED':
      return `<button class="btn btn-accept" type="button" data-action="accept" data-order-id="${order.id}">Accept Order</button>`;
    case 'ACCEPTED':
      return `<button class="btn btn-preparing" type="button" data-action="preparing" data-order-id="${order.id}">Start Preparing</button>`;
    case 'PREPARING':
      return `<button class="btn btn-ready" type="button" data-action="ready" data-order-id="${order.id}">Mark Ready</button>`;
    case 'READY':
      return `<div class="ready-label">Ready for Waiter Pickup</div>`;
    default:
      return '';
  }
}

function renderOrderCard(order) {
  const tableLabel = order.table_number ? `Table ${escapeHtml(order.table_number)}` : 'Table -';
  const orderTime = formatDateTime(order.created_at);
  const badgeInfo = STATUS_BADGE_MAP[order.status] || { label: order.status, cls: 'status-placed' };
  const elapsed = formatElapsed(order.created_at);

  const itemsHtml = (order.items || [])
    .map((item) => {
      const modText = formatModifiers(item.selected_modifiers);
      const modHtml = modText
        ? `<div class="item-modifiers">${escapeHtml(modText)}</div>`
        : '';

      return `
        <li class="order-item-row">
          <div class="order-item-main">
            <span class="item-qty">${escapeHtml(item.quantity)}x</span>
            <span class="item-name">${escapeHtml(item.item_name)}</span>
          </div>
          ${modHtml}
        </li>
      `;
    })
    .join('');

  const notesHtml = order.special_notes
    ? `<div class="order-notes"><strong>Note:</strong> ${escapeHtml(order.special_notes)}</div>`
    : '';

  return `
    <article class="order-card" data-order-id="${order.id}">
      <div class="order-card-header">
        <div>
          <div class="order-number">#${escapeHtml(order.order_number)}</div>
          <div class="order-time">Placed at ${escapeHtml(orderTime)}</div>
        </div>
        <div class="order-meta-right">
          <span class="table-pill">${tableLabel}</span>
          <span class="status-badge ${badgeInfo.cls}">${escapeHtml(badgeInfo.label)}</span>
        </div>
      </div>

      <div class="prep-timer ${elapsed.levelClass}" data-created-at="${escapeHtml(order.created_at)}">
        <span aria-hidden="true">⏱️</span>
        <span>Elapsed: <span class="timer-value">${escapeHtml(elapsed.text)}</span></span>
      </div>

      <ul class="order-items">
        ${itemsHtml}
      </ul>

      ${notesHtml}

      <div class="order-actions">
        ${buildActionControlHtml(order)}
      </div>
    </article>
  `;
}

function matchesSearch(order, query) {
  if (!query) return true;
  const orderNum = String(order.order_number || '').toLowerCase();
  const tableNum = String(order.table_number || '').toLowerCase();
  const notes = String(order.special_notes || '').toLowerCase();
  const itemsMatch = (order.items || []).some((item) =>
    String(item.item_name || '').toLowerCase().includes(query)
  );
  return (
    orderNum.includes(query) ||
    tableNum.includes(query) ||
    notes.includes(query) ||
    itemsMatch
  );
}

function sortOldestFirst(orders) {
  return [...orders].sort((a, b) => {
    const timeDiff = new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
    if (timeDiff !== 0) return timeDiff;
    return (a.id || 0) - (b.id || 0);
  });
}

function applyFiltersAndRender() {
  const sortedOrders = sortOldestFirst(allOrders);
  const filteredOrders = sortedOrders.filter((order) => {
    const statusOk = activeStatusFilter === 'ALL' || order.status === activeStatusFilter;
    return statusOk && matchesSearch(order, searchQuery);
  });

  const grouped = {
    PLACED: [],
    ACCEPTED: [],
    PREPARING: [],
    READY: [],
  };

  filteredOrders.forEach((order) => {
    if (grouped[order.status]) {
      grouped[order.status].push(order);
    }
  });

  const hasActiveFilters = Boolean(searchQuery) || activeStatusFilter !== 'ALL';
  const totalVisible = filteredOrders.length;

  boardEl.classList.toggle('single-column', activeStatusFilter !== 'ALL');

  if (hasLoadedOnce && totalVisible === 0 && hasActiveFilters) {
    emptyGlobalEl.hidden = false;
    boardEl.hidden = true;
    return;
  }

  emptyGlobalEl.hidden = true;
  boardEl.hidden = false;

  STATUS_KEYS.forEach((statusKey) => {
    const colEl = columnElements[statusKey];
    const shouldShowCol = activeStatusFilter === 'ALL' || activeStatusFilter === statusKey;
    colEl.hidden = !shouldShowCol;

    const list = grouped[statusKey];
    countBadges[statusKey].textContent = String(list.length);

    if (list.length === 0) {
      columnContainers[statusKey].innerHTML = `
        <div class="empty-column">
          <span class="empty-column-icon" aria-hidden="true">✨</span>
          <span>No ${escapeHtml(STATUS_BADGE_MAP[statusKey].label.toLowerCase())} orders</span>
        </div>
      `;
    } else {
      columnContainers[statusKey].innerHTML = list.map(renderOrderCard).join('');
    }
  });
}

async function fetchOrders({ showSkeleton = false, notifySuccess = false } = {}) {
  if (!currentUser || isFetching) return;

  isFetching = true;
  if (showSkeleton && !hasLoadedOnce) {
    skeletonEl.hidden = false;
    boardEl.hidden = true;
    emptyGlobalEl.hidden = true;
  }
  btnRefresh.disabled = true;

  try {
    const orders = await apiRequest('/kitchen/orders');
    clearError();
    allOrders = Array.isArray(orders) ? orders : [];
    hasLoadedOnce = true;
    skeletonEl.hidden = true;
    applyFiltersAndRender();
    lastUpdatedEl.textContent = formatDateTime(new Date());
    if (notifySuccess) {
      showToast('Kitchen orders refreshed', 'info');
    }
  } catch (err) {
    skeletonEl.hidden = true;
    boardEl.hidden = false;
    const msg = err.message || 'Failed to load kitchen orders.';
    showError(msg);
    showToast(msg, 'error');
  } finally {
    isFetching = false;
    btnRefresh.disabled = false;
  }
}

async function handleOrderAction(orderId, action, buttonEl) {
  const defaultLabel = buttonEl.textContent;
  buttonEl.disabled = true;
  buttonEl.textContent = 'Updating...';

  try {
    const updated = await apiRequest(`/kitchen/orders/${orderId}/${action}`, {
      method: 'POST',
    });
    clearError();
    showToast(`Order #${updated.order_number} marked as ${updated.status}`, 'success');
    await fetchOrders({ showSkeleton: false });
  } catch (err) {
    const msg = err.message || 'Could not update order status.';
    showError(msg);
    showToast(msg, 'error');
    buttonEl.disabled = false;
    buttonEl.textContent = defaultLabel;
  }
}

function attachBoardListeners() {
  if (!boardEl) return;

  boardEl.addEventListener('click', (event) => {
    const btn = event.target.closest('button[data-action][data-order-id]');
    if (!btn || btn.disabled) return;

    const orderId = btn.getAttribute('data-order-id');
    const action = btn.getAttribute('data-action');
    handleOrderAction(orderId, action, btn);
  });
}

function startTimers() {
  stopTimers();
  refreshTimerId = window.setInterval(() => {
    fetchOrders({ showSkeleton: false });
  }, AUTO_REFRESH_MS);

  prepTimerId = window.setInterval(() => {
    updateLiveTimers();
  }, TIMER_TICK_MS);
}

function stopTimers() {
  if (refreshTimerId !== null) {
    window.clearInterval(refreshTimerId);
    refreshTimerId = null;
  }
  if (prepTimerId !== null) {
    window.clearInterval(prepTimerId);
    prepTimerId = null;
  }
}

if (currentUser) {
  initHeaderAndControls();
  attachBoardListeners();
  fetchOrders({ showSkeleton: true });
  startTimers();
}
