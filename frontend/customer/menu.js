import { API_BASE_URL, publicRequest } from '../shared/api.js';
import { escapeHtml, formatPrice, setupModalHandlers, showToast } from '../shared/utils.js';

const CART_KEY = 'smartdine_cart';

const restaurantNameEl = document.getElementById('restaurant-name');
const tableNumberEl = document.getElementById('table-number');
const searchInputEl = document.getElementById('menu-search');
const vegOnlyEl = document.getElementById('veg-only');
const categoryTabsEl = document.getElementById('category-tabs');
const menuErrorEl = document.getElementById('menu-error');
const menuLoadingEl = document.getElementById('menu-loading');
const menuEmptyEl = document.getElementById('menu-empty');
const menuListEl = document.getElementById('menu-list');

const cartBarEl = document.getElementById('cart-bar');
const cartCountEl = document.getElementById('cart-count');
const cartSubtotalEl = document.getElementById('cart-subtotal');

const itemModalEl = document.getElementById('item-modal');
const modalItemNameEl = document.getElementById('modal-item-name');
const modalItemDescEl = document.getElementById('modal-item-desc');
const modalItemPriceEl = document.getElementById('modal-item-price');
const modalItemGstEl = document.getElementById('modal-item-gst');
const modalModifiersEl = document.getElementById('modal-modifiers');
const qtyMinusBtn = document.getElementById('qty-minus');
const qtyPlusBtn = document.getElementById('qty-plus');
const qtyValueEl = document.getElementById('qty-value');
const addToCartBtn = document.getElementById('btn-add-to-cart');

let categories = [];
let items = [];
let activeCategoryId = 'ALL';
let searchQuery = '';
let vegOnly = false;

let activeModalItem = null;
let activeModalQty = 1;

function ensureSession() {
  const token = localStorage.getItem('smartdine_session_token');
  if (!token) {
    window.location.href = 'index.html';
    return false;
  }
  try {
    const meta = JSON.parse(localStorage.getItem('smartdine_session_meta') || '{}');
    if (meta.restaurant_name) restaurantNameEl.textContent = `🍽️ ${meta.restaurant_name}`;
    if (meta.table_number) tableNumberEl.textContent = meta.table_number;
  } catch (_) {
    // Ignore parse error
  }
  return true;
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
  updateCartBar();
}

function updateCartBar() {
  const cart = getCart();
  if (cart.length === 0) {
    cartBarEl.hidden = true;
    return;
  }

  let totalQty = 0;
  let subtotal = 0;
  cart.forEach((line) => {
    totalQty += Number(line.quantity) || 0;
    const modSum = (line.modifiers || []).reduce((s, m) => s + Number(m.price || 0), 0);
    subtotal += (Number(line.unit_base_price || 0) + modSum) * (Number(line.quantity) || 0);
  });

  cartCountEl.textContent = `${totalQty} ${totalQty === 1 ? 'item' : 'items'}`;
  cartSubtotalEl.textContent = formatPrice(subtotal);
  cartBarEl.hidden = false;
}

function renderCategories() {
  const allBtn = `<button type="button" class="cat-tab ${activeCategoryId === 'ALL' ? 'active' : ''}" data-cat-id="ALL">All</button>`;
  const catBtns = categories
    .map(
      (c) =>
        `<button type="button" class="cat-tab ${activeCategoryId === c.id ? 'active' : ''}" data-cat-id="${c.id}">${escapeHtml(c.name)}</button>`
    )
    .join('');

  categoryTabsEl.innerHTML = allBtn + catBtns;
}

function resolveImageUrl(imageUrl) {
  if (!imageUrl) return '';
  if (imageUrl.startsWith('http')) return imageUrl;
  return `${API_BASE_URL}${imageUrl}`;
}

function renderMenu() {
  const filtered = items.filter((item) => {
    const catOk = activeCategoryId === 'ALL' || item.category_id === activeCategoryId;
    const vegOk = !vegOnly || item.veg === true;
    const qOk =
      !searchQuery ||
      item.name.toLowerCase().includes(searchQuery) ||
      (item.description && item.description.toLowerCase().includes(searchQuery));
    return catOk && vegOk && qOk;
  });

  if (filtered.length === 0) {
    menuListEl.innerHTML = '';
    menuEmptyEl.hidden = false;
    return;
  }

  menuEmptyEl.hidden = true;
  menuListEl.innerHTML = filtered
    .map((item) => {
      const imgUrl = resolveImageUrl(item.image_url);
      const imgHtml = imgUrl
        ? `<img class="menu-card-img" src="${escapeHtml(imgUrl)}" alt="${escapeHtml(item.name)}" loading="lazy">`
        : '';
      const descHtml = item.description
        ? `<p class="item-desc">${escapeHtml(item.description)}</p>`
        : '';

      return `
        <article class="menu-card">
          <div class="menu-card-body">
            <div>
              <div class="item-title-row">
                <span class="veg-dot ${item.veg ? '' : 'non-veg'}" aria-label="${item.veg ? 'Vegetarian' : 'Non-vegetarian'}"></span>
                <h2 class="item-name">${escapeHtml(item.name)}</h2>
              </div>
              ${descHtml}
            </div>
            <div class="item-footer">
              <span class="item-price">${escapeHtml(formatPrice(item.price))}</span>
              <button type="button" class="btn btn-primary btn-add" data-add-item-id="${item.id}">+ Add</button>
            </div>
          </div>
          ${imgHtml}
        </article>
      `;
    })
    .join('');
}

function updateModalTotal() {
  if (!activeModalItem) return;
  let unit = Number(activeModalItem.price) || 0;
  modalModifiersEl.querySelectorAll('input[type="checkbox"]:checked').forEach((cb) => {
    unit += Number(cb.getAttribute('data-mod-price') || 0);
  });
  const total = unit * activeModalQty;
  qtyValueEl.textContent = String(activeModalQty);
  addToCartBtn.textContent = `Add to Cart • ${formatPrice(total)}`;
}

function openItemModal(item) {
  activeModalItem = item;
  activeModalQty = 1;

  modalItemNameEl.textContent = item.name;
  modalItemDescEl.textContent = item.description || '';
  modalItemPriceEl.textContent = formatPrice(item.price);
  modalItemGstEl.textContent = `+ ${item.gst_rate}% GST`;

  if (!item.modifiers || item.modifiers.length === 0) {
    modalModifiersEl.innerHTML = '';
  } else {
    modalModifiersEl.innerHTML = item.modifiers
      .map((grp) => {
        const optsHtml = grp.options
          .map(
            (opt) => `
            <label class="modifier-option">
              <span class="modifier-option-left">
                <input type="checkbox" value="${opt.id}" data-mod-name="${escapeHtml(opt.name)}" data-mod-price="${escapeHtml(opt.price)}">
                <span>${escapeHtml(opt.name)}</span>
              </span>
              <span>+${escapeHtml(formatPrice(opt.price))}</span>
            </label>
          `
          )
          .join('');
        return `
          <div class="modifier-group">
            <div class="modifier-group-title">${escapeHtml(grp.name)}</div>
            ${optsHtml}
          </div>
        `;
      })
      .join('');
  }

  updateModalTotal();
  itemModalEl.hidden = false;
}

function addActiveItemToCart() {
  if (!activeModalItem) return;
  const selectedMods = [];
  modalModifiersEl.querySelectorAll('input[type="checkbox"]:checked').forEach((cb) => {
    selectedMods.push({
      modifier_id: Number(cb.value),
      name: cb.getAttribute('data-mod-name') || '',
      price: cb.getAttribute('data-mod-price') || '0.00',
    });
  });

  const modSignature = selectedMods
    .map((m) => m.modifier_id)
    .sort((a, b) => a - b)
    .join(',');

  const cart = getCart();
  const existing = cart.find(
    (c) => c.menu_item_id === activeModalItem.id && c.mod_signature === modSignature
  );

  if (existing) {
    existing.quantity = Math.min(20, existing.quantity + activeModalQty);
  } else {
    cart.push({
      menu_item_id: activeModalItem.id,
      name: activeModalItem.name,
      unit_base_price: activeModalItem.price,
      gst_rate: activeModalItem.gst_rate,
      quantity: activeModalQty,
      modifiers: selectedMods,
      mod_signature: modSignature,
    });
  }

  saveCart(cart);
  itemModalEl.hidden = true;
  showToast(`Added ${activeModalItem.name} to cart`, 'success');
}

async function loadMenu() {
  menuLoadingEl.hidden = false;
  menuErrorEl.hidden = true;

  try {
    const data = await publicRequest('/public/menu');
    categories = Array.isArray(data.categories) ? data.categories : [];
    items = Array.isArray(data.items) ? data.items : [];
    renderCategories();
    renderMenu();
  } catch (err) {
    if (err.status === 401) {
      window.location.href = 'index.html';
      return;
    }
    menuErrorEl.textContent = err.message || 'Failed to load menu.';
    menuErrorEl.hidden = false;
  } finally {
    menuLoadingEl.hidden = true;
  }
}

if (ensureSession()) {
  setupModalHandlers();
  updateCartBar();
  loadMenu();

  categoryTabsEl.addEventListener('click', (e) => {
    const btn = e.target.closest('.cat-tab[data-cat-id]');
    if (!btn) return;
    const rawId = btn.getAttribute('data-cat-id');
    activeCategoryId = rawId === 'ALL' ? 'ALL' : Number(rawId);
    renderCategories();
    renderMenu();
  });

  searchInputEl.addEventListener('input', (e) => {
    searchQuery = e.target.value.trim().toLowerCase();
    renderMenu();
  });

  vegOnlyEl.addEventListener('change', (e) => {
    vegOnly = e.target.checked;
    renderMenu();
  });

  menuListEl.addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-add-item-id]');
    if (!btn) return;
    const itemId = Number(btn.getAttribute('data-add-item-id'));
    const item = items.find((i) => i.id === itemId);
    if (item) openItemModal(item);
  });

  modalModifiersEl.addEventListener('change', updateModalTotal);

  qtyMinusBtn.addEventListener('click', () => {
    if (activeModalQty > 1) {
      activeModalQty -= 1;
      updateModalTotal();
    }
  });

  qtyPlusBtn.addEventListener('click', () => {
    if (activeModalQty < 20) {
      activeModalQty += 1;
      updateModalTotal();
    }
  });

  addToCartBtn.addEventListener('click', addActiveItemToCart);
}
