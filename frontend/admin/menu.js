import { apiRequest, API_BASE_URL } from '../shared/api.js';
import { requireAuth, logout } from '../shared/auth.js';
import { escapeHtml, formatPrice, showToast, setLoading, setupModalHandlers } from '../shared/utils.js';

const user = requireAuth();
if (user) {
  document.getElementById('user-display-name').textContent = user.full_name;
  document.getElementById('user-role-badge').textContent = user.role.toUpperCase();
}
document.getElementById('btn-logout').addEventListener('click', logout);

// Role permissions check
const canEdit = ['owner', 'manager'].includes(user.role);
const canToggleAvailability = ['owner', 'manager', 'chef'].includes(user.role);

if (!canEdit) {
  document.getElementById('btn-add-category').hidden = true;
  document.getElementById('btn-add-item').hidden = true;
}

let categories = [];
let menuItems = [];
let selectedCategoryId = null;

// Modal Elements
const categoryModal = document.getElementById('category-modal');
const categoryForm = document.getElementById('category-form');
const itemModal = document.getElementById('item-modal');
const itemForm = document.getElementById('item-form');
const imageModal = document.getElementById('image-modal');
const imageForm = document.getElementById('image-form');
const modifiersModal = document.getElementById('modifiers-modal');
const modifierForm = document.getElementById('modifier-form');

// Attach common modal handlers (X button, Cancel button, backdrop click, Escape key)
setupModalHandlers();

// Load Categories
async function loadCategories() {
  try {
    const res = await apiRequest('/admin/categories');
    categories = res.items || [];
    renderCategories();
    populateCategoryDropdowns();
  } catch (err) {
    showToast(`Failed to load categories: ${err.message}`, 'error');
  }
}

function renderCategories() {
  const container = document.getElementById('categories-list');
  container.innerHTML = '';

  const allItem = document.createElement('div');
  allItem.className = `category-item ${selectedCategoryId === null ? 'active' : ''}`;
  allItem.innerHTML = `<span>All Categories</span>`;
  allItem.addEventListener('click', () => {
    selectedCategoryId = null;
    renderCategories();
    loadMenuItems();
  });
  container.appendChild(allItem);

  categories.forEach((cat) => {
    const div = document.createElement('div');
    div.className = `category-item ${selectedCategoryId === cat.id ? 'active' : ''}`;
    div.innerHTML = `
      <span>${escapeHtml(cat.name)}</span>
      ${canEdit ? `
        <div class="cat-actions">
          <button class="btn btn-outline btn-sm btn-edit-cat" data-id="${cat.id}">✏️</button>
          <button class="btn btn-outline btn-sm btn-del-cat" data-id="${cat.id}">🗑️</button>
        </div>
      ` : ''}
    `;

    div.querySelector('span').addEventListener('click', () => {
      selectedCategoryId = cat.id;
      renderCategories();
      loadMenuItems();
    });

    if (canEdit) {
      div.querySelector('.btn-edit-cat').addEventListener('click', (e) => {
        e.stopPropagation();
        openCategoryModal(cat);
      });
      div.querySelector('.btn-del-cat').addEventListener('click', async (e) => {
        e.stopPropagation();
        if (confirm(`Delete category "${cat.name}"?`)) {
          await deleteCategory(cat.id);
        }
      });
    }

    container.appendChild(div);
  });
}

function populateCategoryDropdowns() {
  const filterCat = document.getElementById('filter-category');
  const itemCat = document.getElementById('item-category');

  filterCat.innerHTML = '<option value="">All Categories</option>';
  itemCat.innerHTML = '';

  categories.forEach((cat) => {
    filterCat.innerHTML += `<option value="${cat.id}">${escapeHtml(cat.name)}</option>`;
    itemCat.innerHTML += `<option value="${cat.id}">${escapeHtml(cat.name)}</option>`;
  });
}

// Category CRUD
document.getElementById('btn-add-category').addEventListener('click', () => {
  openCategoryModal();
});

function openCategoryModal(cat = null) {
  document.getElementById('category-id').value = cat ? cat.id : '';
  document.getElementById('category-name').value = cat ? cat.name : '';
  document.getElementById('category-desc').value = cat ? cat.description || '' : '';
  document.getElementById('category-order').value = cat ? cat.display_order : 0;
  document.getElementById('category-modal-title').textContent = cat ? 'Edit Category' : 'Add Category';
  categoryModal.hidden = false;
}

categoryForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const catId = document.getElementById('category-id').value;
  const payload = {
    name: document.getElementById('category-name').value.trim(),
    description: document.getElementById('category-desc').value.trim() || null,
    display_order: Number(document.getElementById('category-order').value) || 0,
  };

  try {
    if (catId) {
      await apiRequest(`/admin/categories/${catId}`, { method: 'PUT', body: JSON.stringify(payload) });
      showToast('Category updated successfully', 'success');
    } else {
      await apiRequest('/admin/categories', { method: 'POST', body: JSON.stringify(payload) });
      showToast('Category created successfully', 'success');
    }
    categoryModal.hidden = true;
    await loadCategories();
  } catch (err) {
    showToast(err.message, 'error');
  }
});

async function deleteCategory(id) {
  try {
    await apiRequest(`/admin/categories/${id}`, { method: 'DELETE' });
    showToast('Category deleted', 'success');
    if (selectedCategoryId === id) selectedCategoryId = null;
    await loadCategories();
    await loadMenuItems();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

// Load Menu Items
async function loadMenuItems() {
  const search = document.getElementById('search-input').value.trim();
  const availability = document.getElementById('filter-availability').value;
  let catId = selectedCategoryId;
  if (!catId) {
    const filterCatVal = document.getElementById('filter-category').value;
    if (filterCatVal) catId = filterCatVal;
  }

  let query = '/admin/menu-items?page_size=100';
  if (catId) query += `&category_id=${catId}`;
  if (availability) query += `&is_available=${availability}`;
  if (search) query += `&search=${encodeURIComponent(search)}`;

  try {
    const res = await apiRequest(query);
    menuItems = res.items || [];
    renderMenuItems();
  } catch (err) {
    showToast(`Failed to load menu items: ${err.message}`, 'error');
  }
}

function renderMenuItems() {
  const grid = document.getElementById('items-grid');
  grid.innerHTML = '';

  if (menuItems.length === 0) {
    grid.innerHTML = '<p class="text-muted">No dishes found matching criteria.</p>';
    return;
  }

  menuItems.forEach((item) => {
    const card = document.createElement('div');
    card.className = 'dish-card';

    const fullImageUrl = item.image_url
      ? (item.image_url.startsWith('http') ? item.image_url : `${API_BASE_URL}${item.image_url}`)
      : null;

    card.innerHTML = `
      <div class="dish-img-wrap">
        ${fullImageUrl ? `<img class="dish-img" src="${fullImageUrl}" alt="${escapeHtml(item.name)}">` : `<span class="dish-placeholder">🍲</span>`}
        <span class="veg-tag ${item.is_veg ? 'veg' : 'non-veg'}">
          ${item.is_veg ? '● VEG' : '▲ NON-VEG'}
        </span>
      </div>
      <div class="dish-body">
        <div class="dish-title-row">
          <span class="dish-name">${escapeHtml(item.name)}</span>
          <span class="dish-price">${formatPrice(item.price)}</span>
        </div>
        <p class="dish-desc">${escapeHtml(item.description || 'No description.')}</p>
        <div class="dish-meta">
          <span>⏱️ ${item.preparation_time_minutes} min</span>
          <span>GST: ${item.gst_rate}%</span>
          <span>Modifiers: ${(item.modifiers || []).length}</span>
        </div>
        <div class="dish-actions">
          <label class="switch">
            <input type="checkbox" class="toggle-avail" data-id="${item.id}" ${item.is_available ? 'checked' : ''} ${!canToggleAvailability ? 'disabled' : ''}>
            <span class="slider"></span>
            <span>${item.is_available ? 'In Stock' : 'Out'}</span>
          </label>
          <div class="btn-group">
            ${canEdit ? `
              <button class="btn btn-outline btn-sm btn-image" data-id="${item.id}" title="Upload Photo">📷</button>
              <button class="btn btn-outline btn-sm btn-mod" data-id="${item.id}" title="Modifiers">⚙️</button>
              <button class="btn btn-outline btn-sm btn-edit" data-id="${item.id}">✏️</button>
              <button class="btn btn-outline btn-sm btn-del" data-id="${item.id}">🗑️</button>
            ` : ''}
          </div>
        </div>
      </div>
    `;

    // Event listeners
    if (canToggleAvailability) {
      card.querySelector('.toggle-avail').addEventListener('change', async (e) => {
        try {
          await apiRequest(`/admin/menu-items/${item.id}/availability`, {
            method: 'PATCH',
            body: JSON.stringify({ is_available: e.target.checked }),
          });
          showToast(`Updated availability for "${item.name}"`, 'success');
          loadMenuItems();
        } catch (err) {
          e.target.checked = !e.target.checked;
          showToast(err.message, 'error');
        }
      });
    }

    if (canEdit) {
      card.querySelector('.btn-image').addEventListener('click', () => openImageModal(item.id));
      card.querySelector('.btn-mod').addEventListener('click', () => openModifiersModal(item));
      card.querySelector('.btn-edit').addEventListener('click', () => openItemModal(item));
      card.querySelector('.btn-del').addEventListener('click', async () => {
        if (confirm(`Delete "${item.name}"?`)) {
          await deleteMenuItem(item.id);
        }
      });
    }

    grid.appendChild(card);
  });
}

// Menu Item CRUD
document.getElementById('btn-add-item').addEventListener('click', () => openItemModal());

function openItemModal(item = null) {
  document.getElementById('item-id').value = item ? item.id : '';
  document.getElementById('item-category').value = item ? item.category_id : (categories[0]?.id || '');
  document.getElementById('item-name').value = item ? item.name : '';
  document.getElementById('item-desc').value = item ? item.description || '' : '';
  document.getElementById('item-price').value = item ? item.price : '';
  document.getElementById('item-prep').value = item ? item.preparation_time_minutes : 15;
  document.getElementById('item-gst').value = item ? item.gst_rate : 5.00;
  document.getElementById('item-veg').checked = item ? item.is_veg : true;
  document.getElementById('item-modal-title').textContent = item ? 'Edit Dish' : 'Add Dish';
  itemModal.hidden = false;
}

itemForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const itemId = document.getElementById('item-id').value;
  const payload = {
    category_id: Number(document.getElementById('item-category').value),
    name: document.getElementById('item-name').value.trim(),
    description: document.getElementById('item-desc').value.trim() || null,
    price: document.getElementById('item-price').value,
    preparation_time_minutes: Number(document.getElementById('item-prep').value),
    gst_rate: document.getElementById('item-gst').value,
    is_veg: document.getElementById('item-veg').checked,
    is_available: true,
  };

  try {
    if (itemId) {
      await apiRequest(`/admin/menu-items/${itemId}`, { method: 'PUT', body: JSON.stringify(payload) });
      showToast('Dish updated successfully', 'success');
    } else {
      await apiRequest('/admin/menu-items', { method: 'POST', body: JSON.stringify(payload) });
      showToast('Dish created successfully', 'success');
    }
    itemModal.hidden = true;
    await loadMenuItems();
  } catch (err) {
    showToast(err.message, 'error');
  }
});

async function deleteMenuItem(id) {
  try {
    await apiRequest(`/admin/menu-items/${id}`, { method: 'DELETE' });
    showToast('Dish deleted successfully', 'success');
    await loadMenuItems();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

// Image Upload
function openImageModal(itemId) {
  document.getElementById('upload-item-id').value = itemId;
  document.getElementById('item-image-file').value = '';
  document.getElementById('image-preview-container').hidden = true;
  imageModal.hidden = false;
}

document.getElementById('item-image-file').addEventListener('change', (e) => {
  const file = e.target.files[0];
  if (file) {
    const reader = new FileReader();
    reader.onload = (evt) => {
      document.getElementById('image-preview').src = evt.target.result;
      document.getElementById('image-preview-container').hidden = false;
    };
    reader.readAsDataURL(file);
  }
});

imageForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const itemId = document.getElementById('upload-item-id').value;
  const fileInput = document.getElementById('item-image-file');
  if (!fileInput.files[0]) return;

  const formData = new FormData();
  formData.append('file', fileInput.files[0]);

  try {
    await apiRequest(`/admin/menu-items/${itemId}/image`, {
      method: 'POST',
      body: formData,
    });
    showToast('Image uploaded successfully', 'success');
    imageModal.hidden = true;
    await loadMenuItems();
  } catch (err) {
    showToast(err.message, 'error');
  }
});

// Modifiers
async function openModifiersModal(item) {
  document.getElementById('mod-item-id').value = item.id;
  document.getElementById('modifiers-modal-title').textContent = `Modifiers for ${item.name}`;
  document.getElementById('mod-group').value = '';
  document.getElementById('mod-name').value = '';
  document.getElementById('mod-price').value = '0.00';
  modifiersModal.hidden = false;
  await loadModifiersList(item.id);
}

async function loadModifiersList(itemId) {
  const listEl = document.getElementById('modifiers-list');
  listEl.innerHTML = 'Loading...';
  try {
    const mods = await apiRequest(`/admin/menu-items/${itemId}/modifiers`);
    listEl.innerHTML = '';
    if (mods.length === 0) {
      listEl.innerHTML = '<p class="text-muted">No modifiers added yet.</p>';
      return;
    }

    mods.forEach((mod) => {
      const itemEl = document.createElement('div');
      itemEl.className = 'mod-item';
      itemEl.innerHTML = `
        <span><strong>${escapeHtml(mod.group_name)}:</strong> ${escapeHtml(mod.name)} (+${formatPrice(mod.price_delta)})</span>
        <button class="btn btn-outline btn-sm btn-del-mod" data-id="${mod.id}">🗑️</button>
      `;
      itemEl.querySelector('.btn-del-mod').addEventListener('click', async () => {
        if (confirm(`Delete modifier "${mod.name}"?`)) {
          await apiRequest(`/admin/modifiers/${mod.id}`, { method: 'DELETE' });
          showToast('Modifier removed', 'success');
          await loadModifiersList(itemId);
          await loadMenuItems();
        }
      });
      listEl.appendChild(itemEl);
    });
  } catch (err) {
    listEl.innerHTML = `<p class="text-danger">${err.message}</p>`;
  }
}

modifierForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const itemId = document.getElementById('mod-item-id').value;
  const payload = {
    group_name: document.getElementById('mod-group').value.trim(),
    name: document.getElementById('mod-name').value.trim(),
    price_delta: document.getElementById('mod-price').value,
    is_available: true,
  };

  try {
    await apiRequest(`/admin/menu-items/${itemId}/modifiers`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    showToast('Modifier added', 'success');
    document.getElementById('mod-name').value = '';
    document.getElementById('mod-price').value = '0.00';
    await loadModifiersList(itemId);
    await loadMenuItems();
  } catch (err) {
    showToast(err.message, 'error');
  }
});

// Search & filter listeners
document.getElementById('search-input').addEventListener('input', loadMenuItems);
document.getElementById('filter-category').addEventListener('change', (e) => {
  selectedCategoryId = e.target.value ? Number(e.target.value) : null;
  renderCategories();
  loadMenuItems();
});
document.getElementById('filter-availability').addEventListener('change', loadMenuItems);

// Initial load
loadCategories().then(loadMenuItems);
