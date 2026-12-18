import { publicRequest } from '../shared/api.js';
import { escapeHtml, formatPrice, setLoading, showToast } from '../shared/utils.js';

const CART_KEY = 'smartdine_cart';

const errorEl = document.getElementById('cart-error');
const emptyEl = document.getElementById('cart-empty');
const contentEl = document.getElementById('cart-content');
const itemsContainerEl = document.getElementById('cart-items');
const notesInputEl = document.getElementById('special-notes');
const subtotalEl = document.getElementById('summary-subtotal');
const gstEl = document.getElementById('summary-gst');
const totalEl = document.getElementById('summary-total');
const placeOrderBtn = document.getElementById('btn-place-order');

if (!localStorage.getItem('smartdine_session_token')) {
  window.location.href = 'index.html';
} else {
  renderCart();
}

function getCart() {
  try {
    const raw = localStorage.getItem(CART_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch (_) {
    return [];
  }
}

function saveCart(cart) {
  localStorage.setItem(CART_KEY, JSON.stringify(cart));
}

function roundCents(value) {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

function renderCart() {
  const cart = getCart();
  if (cart.length === 0) {
    emptyEl.hidden = false;
    contentEl.hidden = true;
    return;
  }

  emptyEl.hidden = true;
  contentEl.hidden = false;

  let subtotal = 0;
  let gstTotal = 0;

  itemsContainerEl.innerHTML = cart
    .map((line, index) => {
      const modSum = (line.modifiers || []).reduce((s, m) => s + Number(m.price || 0), 0);
      const unitPrice = Number(line.unit_base_price || 0) + modSum;
      const gstRate = Number(line.gst_rate || 0);
      const unitGst = roundCents((unitPrice * gstRate) / 100);
      const qty = Number(line.quantity) || 1;

      subtotal += unitPrice * qty;
      gstTotal += unitGst * qty;

      const modNames = (line.modifiers || []).map((m) => m.name).filter(Boolean).join(', ');
      const modHtml = modNames
        ? `<div class="cart-item-mods">${escapeHtml(modNames)}</div>`
        : '';

      return `
        <div class="cart-row" data-index="${index}">
          <div class="cart-item-info">
            <div class="cart-item-name">${escapeHtml(line.name)}</div>
            ${modHtml}
            <div class="cart-item-unit">${escapeHtml(formatPrice(unitPrice))} each</div>
          </div>
          <div class="cart-row-right">
            <div class="qty-controls">
              <button type="button" class="btn btn-outline btn-qty" data-cart-action="dec" data-index="${index}" aria-label="Decrease quantity">-</button>
              <span class="qty-val">${escapeHtml(qty)}</span>
              <button type="button" class="btn btn-outline btn-qty" data-cart-action="inc" data-index="${index}" aria-label="Increase quantity">+</button>
            </div>
            <div class="line-price">${escapeHtml(formatPrice(unitPrice * qty))}</div>
            <button type="button" class="btn-remove" data-cart-action="remove" data-index="${index}">Remove</button>
          </div>
        </div>
      `;
    })
    .join('');

  subtotalEl.textContent = formatPrice(subtotal);
  gstEl.textContent = formatPrice(gstTotal);
  totalEl.textContent = formatPrice(subtotal + gstTotal);
}

itemsContainerEl.addEventListener('click', (e) => {
  const btn = e.target.closest('button[data-cart-action]');
  if (!btn) return;
  const action = btn.getAttribute('data-cart-action');
  const idx = Number(btn.getAttribute('data-index'));
  const cart = getCart();
  if (!cart[idx]) return;

  if (action === 'inc') {
    cart[idx].quantity = Math.min(20, cart[idx].quantity + 1);
  } else if (action === 'dec') {
    if (cart[idx].quantity > 1) {
      cart[idx].quantity -= 1;
    } else {
      cart.splice(idx, 1);
    }
  } else if (action === 'remove') {
    cart.splice(idx, 1);
  }

  saveCart(cart);
  renderCart();
});

placeOrderBtn.addEventListener('click', async () => {
  const cart = getCart();
  if (cart.length === 0) return;

  errorEl.hidden = true;
  setLoading(placeOrderBtn, true, 'Place Order');

  const payload = {
    items: cart.map((line) => ({
      menu_item_id: line.menu_item_id,
      quantity: line.quantity,
      modifiers: (line.modifiers || []).map((m) => ({ modifier_id: m.modifier_id })),
    })),
    special_notes: notesInputEl.value.trim() || null,
  };

  try {
    const order = await publicRequest('/public/orders', {
      method: 'POST',
      body: JSON.stringify(payload),
    });

    localStorage.removeItem(CART_KEY);
    showToast(`Order #${order.order_number || order.order_id} placed!`, 'success');
    window.location.href = 'track.html';
  } catch (err) {
    if (err.status === 401) {
      window.location.href = 'index.html';
      return;
    }
    errorEl.textContent = err.message || 'Could not place order. Please try again.';
    errorEl.hidden = false;
    setLoading(placeOrderBtn, false, 'Place Order');
  }
});
