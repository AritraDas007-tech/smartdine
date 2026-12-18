import { publicRequest } from '../shared/api.js';
import { escapeHtml, formatPrice } from '../shared/utils.js';

const errorEl = document.getElementById('payment-error');
const tableInfoEl = document.getElementById('bill-table-info');
const billOrdersEl = document.getElementById('bill-orders');
const grandTotalEl = document.getElementById('bill-grand-total');

if (!localStorage.getItem('smartdine_session_token')) {
  window.location.href = 'index.html';
} else {
  try {
    const meta = JSON.parse(localStorage.getItem('smartdine_session_meta') || '{}');
    tableInfoEl.textContent = `${meta.restaurant_name || 'Restaurant'} • Table ${meta.table_number || '-'}`;
  } catch (_) {
    tableInfoEl.textContent = 'Active table session';
  }
  loadBill();
}

async function loadBill() {
  try {
    const orders = await publicRequest('/public/orders');
    const activeOrders = (Array.isArray(orders) ? orders : []).filter(
      (o) => o.status !== 'CANCELLED'
    );

    if (activeOrders.length === 0) {
      billOrdersEl.innerHTML = '<div class="bill-row"><span>No active orders in this session.</span><span>₹0.00</span></div>';
      grandTotalEl.textContent = '₹0.00';
      return;
    }

    let grandTotal = 0;
    billOrdersEl.innerHTML = activeOrders
      .map((o) => {
        grandTotal += Number(o.total) || 0;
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
  } catch (err) {
    if (err.status === 401) {
      window.location.href = 'index.html';
      return;
    }
    errorEl.textContent = err.message || 'Failed to load bill summary.';
    errorEl.hidden = false;
  }
}
