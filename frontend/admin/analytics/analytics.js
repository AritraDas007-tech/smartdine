/**
 * SmartDine AI - Analytics Dashboard Logic
 */
import { apiRequest } from '../../shared/api.js';
import { requireAuth, logout } from '../../shared/auth.js';
import { escapeHtml, formatPrice, showToast } from '../../shared/utils.js';

const currentUser = requireAuth(['owner', 'manager']);

const userDisplayNameEl = document.getElementById('user-display-name');
const userRoleBadgeEl = document.getElementById('user-role-badge');
const btnLogout = document.getElementById('btn-logout');
const errorEl = document.getElementById('analytics-error');

const periodChips = document.querySelectorAll('.filter-chip[data-period]');
const customRangeBox = document.getElementById('custom-range-box');
const startDateInput = document.getElementById('start-date');
const endDateInput = document.getElementById('end-date');
const btnApplyRange = document.getElementById('btn-apply-range');
const btnExportCsv = document.getElementById('btn-export-csv');
const btnExportJson = document.getElementById('btn-export-json');

const kpiRevenueEl = document.getElementById('kpi-revenue');
const kpiOrdersEl = document.getElementById('kpi-orders');
const kpiAovEl = document.getElementById('kpi-aov');
const kpiActiveEl = document.getElementById('kpi-active');

const chartRevenueEl = document.getElementById('chart-revenue');
const chartOrdersEl = document.getElementById('chart-orders');
const chartStatusEl = document.getElementById('chart-status');
const chartTopItemsEl = document.getElementById('chart-top-items');
const chartPaymentsEl = document.getElementById('chart-payments');
const tableUtilSummaryEl = document.getElementById('table-util-summary');

const tblBestItemsEl = document.getElementById('tbl-best-items');
const tblWorstItemsEl = document.getElementById('tbl-worst-items');
const tblDailyRevenueEl = document.getElementById('tbl-daily-revenue');

let activePeriod = '7d';

function buildPeriodQuery() {
  if (activePeriod === 'custom') {
    const s = startDateInput.value;
    const e = endDateInput.value;
    return `period=custom&start_date=${encodeURIComponent(s)}&end_date=${encodeURIComponent(e)}`;
  }
  return `period=${encodeURIComponent(activePeriod)}`;
}

function renderVerticalBarChart(container, points, valueKey, labelFormatter, isOrders = false) {
  if (!points || points.length === 0) {
    container.innerHTML = '<div class="empty-note">No data for this period.</div>';
    return;
  }

  const slice = points.slice(-14);
  const maxVal = Math.max(1, ...slice.map((p) => Number(p[valueKey]) || 0));

  container.innerHTML = slice
    .map((p) => {
      const val = Number(p[valueKey]) || 0;
      const pct = Math.max(4, Math.round((val / maxVal) * 100));
      const shortDate = String(p.date || '').slice(5);
      return `
        <div class="bar-col">
          <span class="bar-val">${escapeHtml(labelFormatter(val))}</span>
          <div class="bar-fill ${isOrders ? 'orders-bar' : ''}" style="height: ${pct}%;"></div>
          <span class="bar-lbl">${escapeHtml(shortDate)}</span>
        </div>
      `;
    })
    .join('');
}

function renderHorizontalBars(container, rows, labelKey, valueKey, formatter) {
  if (!rows || rows.length === 0) {
    container.innerHTML = '<div class="empty-note">No data available.</div>';
    return;
  }

  const maxVal = Math.max(1, ...rows.map((r) => Number(r[valueKey]) || 0));
  container.innerHTML = rows
    .map((row) => {
      const val = Number(row[valueKey]) || 0;
      const pct = val > 0 ? Math.max(4, Math.round((val / maxVal) * 100)) : 0;
      return `
        <div class="hbar-item">
          <div class="hbar-head">
            <span>${escapeHtml(row[labelKey])}</span>
            <strong>${escapeHtml(formatter(val, row))}</strong>
          </div>
          <div class="hbar-track">
            <div class="hbar-fill" style="width: ${pct}%;"></div>
          </div>
        </div>
      `;
    })
    .join('');
}

function renderItemsTable(tbody, items) {
  if (!items || items.length === 0) {
    tbody.innerHTML = '<tr><td colspan="3" class="empty-note">No item sales in this period.</td></tr>';
    return;
  }
  tbody.innerHTML = items
    .map(
      (i) => `
      <tr>
        <td>${escapeHtml(i.item_name)}</td>
        <td class="num">${escapeHtml(i.quantity_sold)}</td>
        <td class="num">${escapeHtml(formatPrice(i.revenue))}</td>
      </tr>
    `
    )
    .join('');
}

function renderDailyRevenueTable(tbody, rows) {
  if (!rows || rows.length === 0) {
    tbody.innerHTML = '<tr><td colspan="3" class="empty-note">No revenue records.</td></tr>';
    return;
  }
  tbody.innerHTML = [...rows]
    .reverse()
    .map(
      (r) => `
      <tr>
        <td>${escapeHtml(r.date)}</td>
        <td class="num">${escapeHtml(r.orders)}</td>
        <td class="num">${escapeHtml(formatPrice(r.revenue))}</td>
      </tr>
    `
    )
    .join('');
}

async function loadAnalytics() {
  if (activePeriod === 'custom' && (!startDateInput.value || !endDateInput.value)) {
    return;
  }

  errorEl.hidden = true;
  const qs = buildPeriodQuery();

  try {
    const [dashboard, revenue, orders, menu, payments, tables] = await Promise.all([
      apiRequest('/analytics/dashboard'),
      apiRequest(`/analytics/revenue?${qs}`),
      apiRequest(`/analytics/orders?${qs}`),
      apiRequest(`/analytics/menu?${qs}`),
      apiRequest(`/analytics/payments?${qs}`),
      apiRequest(`/analytics/tables?${qs}`),
    ]);

    kpiRevenueEl.textContent = formatPrice(dashboard.todays_revenue);
    kpiOrdersEl.textContent = String(dashboard.todays_orders);
    kpiAovEl.textContent = formatPrice(dashboard.average_order_value);
    kpiActiveEl.textContent = String(dashboard.active_orders);

    const daily = revenue.daily_breakdown || [];
    renderVerticalBarChart(chartRevenueEl, daily, 'revenue', (v) => `₹${Math.round(v)}`);
    renderVerticalBarChart(chartOrdersEl, daily, 'orders', (v) => String(v), true);

    renderHorizontalBars(chartStatusEl, orders.by_status || [], 'status', 'count', (v) => String(v));
    renderHorizontalBars(
      chartTopItemsEl,
      menu.top_selling_items || [],
      'item_name',
      'quantity_sold',
      (v) => `${v} sold`
    );
    renderHorizontalBars(
      chartPaymentsEl,
      payments.breakdown || [],
      'method',
      'total_amount',
      (v, row) => `${formatPrice(v)} (${row.count})`
    );

    const avgMin = tables.average_dining_minutes !== null ? `${tables.average_dining_minutes} min` : 'N/A';
    tableUtilSummaryEl.innerHTML = `
      <div class="util-row"><span>Active Tables</span><strong>${escapeHtml(tables.active_tables)}</strong></div>
      <div class="util-row"><span>Currently Occupied</span><strong>${escapeHtml(tables.occupied_tables)}</strong></div>
      <div class="util-row"><span>Occupancy Rate</span><strong>${escapeHtml(tables.utilization_percent)}%</strong></div>
      <div class="util-row"><span>Avg Dining Time</span><strong>${escapeHtml(avgMin)}</strong></div>
    `;

    renderItemsTable(tblBestItemsEl, menu.top_selling_items || []);
    renderItemsTable(tblWorstItemsEl, menu.least_selling_items || []);
    renderDailyRevenueTable(tblDailyRevenueEl, daily);
  } catch (err) {
    errorEl.textContent = err.message || 'Failed to load analytics data.';
    errorEl.hidden = false;
  }
}

async function exportReport(format) {
  if (activePeriod === 'custom' && (!startDateInput.value || !endDateInput.value)) {
    showToast('Please select both start and end dates first.', 'error');
    return;
  }
  const qs = buildPeriodQuery();
  try {
    const result = await apiRequest(`/analytics/export?format=${format}&${qs}`);
    const blob =
      result instanceof Blob
        ? result
        : new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `analytics_${activePeriod}.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (err) {
    showToast(err.message || 'Export failed.', 'error');
  }
}

if (currentUser) {
  userDisplayNameEl.textContent = currentUser.full_name || currentUser.email;
  userRoleBadgeEl.textContent = (currentUser.role || 'owner').toUpperCase();
  btnLogout.addEventListener('click', logout);

  periodChips.forEach((chip) => {
    chip.addEventListener('click', () => {
      activePeriod = chip.getAttribute('data-period') || '7d';
      periodChips.forEach((c) => c.classList.toggle('active', c === chip));
      customRangeBox.hidden = activePeriod !== 'custom';
      if (activePeriod !== 'custom') {
        loadAnalytics();
      }
    });
  });

  btnApplyRange.addEventListener('click', () => {
    if (!startDateInput.value || !endDateInput.value) {
      showToast('Select both start and end dates.', 'error');
      return;
    }
    loadAnalytics();
  });

  btnExportCsv.addEventListener('click', () => exportReport('csv'));
  btnExportJson.addEventListener('click', () => exportReport('json'));

  loadAnalytics();
}
