import { apiRequest } from '../shared/api.js';
import { requireAuth, logout } from '../shared/auth.js';
import { escapeHtml, showToast, setupModalHandlers } from '../shared/utils.js';

const user = requireAuth();
if (user) {
  document.getElementById('user-display-name').textContent = user.full_name;
  document.getElementById('user-role-badge').textContent = user.role.toUpperCase();
}
document.getElementById('btn-logout').addEventListener('click', logout);

const canEdit = ['owner', 'manager'].includes(user.role);
if (!canEdit) {
  document.getElementById('btn-add-table').hidden = true;
}

let tables = [];
const qrBlobUrls = new Map();

const tableModal = document.getElementById('table-modal');
const tableForm = document.getElementById('table-form');
const tablesGrid = document.getElementById('tables-grid');
const printArea = document.getElementById('print-area');

// Attach common modal handlers (X button, Cancel button, backdrop click, Escape key)
setupModalHandlers();

function revokeQrBlobUrls() {
  qrBlobUrls.forEach((url) => URL.revokeObjectURL(url));
  qrBlobUrls.clear();
}

async function loadTables() {
  try {
    const res = await apiRequest('/admin/tables?page_size=100');
    tables = res.items || [];
    renderTablesSkeleton();
    await fetchAndRenderQrCodes();
  } catch (err) {
    showToast(`Failed to load tables: ${err.message}`, 'error');
  }
}

function renderTablesSkeleton() {
  tablesGrid.innerHTML = '';
  if (tables.length === 0) {
    tablesGrid.innerHTML = '<p class="text-muted">No tables found.</p>';
    printArea.innerHTML = '';
    return;
  }

  tables.forEach((table) => {
    const card = document.createElement('div');
    card.className = 'table-card';
    card.id = `table-card-${table.id}`;

    card.innerHTML = `
      <div class="table-card-header">
        <span class="table-number-label">Table ${escapeHtml(table.table_number)}</span>
        <span class="badge ${table.status === 'available' ? 'badge-success' : 'badge-pending'}">${escapeHtml(table.status)}</span>
      </div>
      <div class="qr-preview-wrap">
        <div class="qr-loading-placeholder" id="qr-loading-${table.id}">Loading QR code...</div>
        <img class="qr-img" id="qr-img-${table.id}" alt="QR for Table ${escapeHtml(table.table_number)}" hidden>
      </div>
      <p class="table-capacity-text">Capacity: <strong>${table.capacity} Guests</strong></p>
      <div class="table-card-actions">
        <div class="btn-row">
          <button type="button" class="btn btn-outline btn-sm btn-download-qr" data-id="${table.id}" id="btn-download-${table.id}" disabled>💾 Download PNG</button>
          ${canEdit ? `<button type="button" class="btn btn-outline btn-sm btn-regen" data-id="${table.id}">🔄 Regenerate</button>` : ''}
        </div>
        ${canEdit ? `
          <div class="btn-row">
            <button type="button" class="btn btn-outline btn-sm btn-edit-table" data-id="${table.id}">✏️ Edit</button>
            <button type="button" class="btn btn-outline btn-sm btn-del-table" data-id="${table.id}">🗑️ Delete</button>
          </div>
        ` : ''}
      </div>
    `;

    if (canEdit) {
      card.querySelector('.btn-regen').addEventListener('click', async () => {
        if (confirm(`Regenerate QR token for Table ${table.table_number}? Previously printed QR codes will be permanently invalidated.`)) {
          await regenerateTableQR(table.id);
        }
      });

      card.querySelector('.btn-edit-table').addEventListener('click', () => {
        openTableModal(table);
      });

      card.querySelector('.btn-del-table').addEventListener('click', async () => {
        if (confirm(`Delete Table ${table.table_number}?`)) {
          await deleteTable(table.id);
        }
      });
    }

    tablesGrid.appendChild(card);
  });
}

async function fetchAndRenderQrCodes() {
  revokeQrBlobUrls();
  printArea.innerHTML = '';

  await Promise.all(
    tables.map(async (table) => {
      try {
        const blob = await apiRequest(`/admin/tables/${table.id}/qr?t=${Date.now()}`, {
          cache: 'no-store',
        });
        const objectUrl = URL.createObjectURL(blob);
        qrBlobUrls.set(table.id, objectUrl);

        // Update screen card
        const imgEl = document.getElementById(`qr-img-${table.id}`);
        const loadingEl = document.getElementById(`qr-loading-${table.id}`);
        const downloadBtn = document.getElementById(`btn-download-${table.id}`);

        if (imgEl && loadingEl) {
          imgEl.src = objectUrl;
          imgEl.hidden = false;
          loadingEl.hidden = true;
        }

        if (downloadBtn) {
          downloadBtn.disabled = false;
          downloadBtn.onclick = () => {
            const link = document.createElement('a');
            link.href = objectUrl;
            link.download = `table_${table.table_number}_qr.png`;
            document.body.appendChild(link);
            link.click();
            link.remove();
          };
        }

        // Render printable QR item
        const printCard = document.createElement('div');
        printCard.className = 'print-qr-card';
        printCard.innerHTML = `
          <div class="print-brand">SmartDine AI</div>
          <div class="print-table-num">TABLE ${escapeHtml(table.table_number)}</div>
          <img class="print-qr-img" src="${objectUrl}" alt="QR Code">
          <div class="print-instructions">Scan to View Menu & Order</div>
          <div class="print-subtext">Contactless Dining</div>
        `;
        printArea.appendChild(printCard);
      } catch (err) {
        const loadingEl = document.getElementById(`qr-loading-${table.id}`);
        if (loadingEl) {
          loadingEl.textContent = 'Failed to load QR';
          loadingEl.style.color = 'var(--error-color)';
        }
      }
    })
  );
}

document.getElementById('btn-print-all').addEventListener('click', () => {
  window.print();
});

document.getElementById('btn-add-table').addEventListener('click', () => {
  openTableModal();
});

function openTableModal(table = null) {
  document.getElementById('table-id').value = table ? table.id : '';
  document.getElementById('table-number').value = table ? table.table_number : '';
  document.getElementById('table-capacity').value = table ? table.capacity : 4;

  const statusGroup = document.getElementById('status-group');
  if (table) {
    statusGroup.hidden = false;
    document.getElementById('table-status').value = table.status;
  } else {
    statusGroup.hidden = true;
  }

  document.getElementById('table-modal-title').textContent = table ? 'Edit Table' : 'Add Table';
  tableModal.hidden = false;
}

tableForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const tableId = document.getElementById('table-id').value;
  const payload = {
    table_number: document.getElementById('table-number').value.trim(),
    capacity: Number(document.getElementById('table-capacity').value),
  };

  if (tableId) {
    payload.status = document.getElementById('table-status').value;
  }

  try {
    if (tableId) {
      await apiRequest(`/admin/tables/${tableId}`, { method: 'PUT', body: JSON.stringify(payload) });
      showToast('Table updated successfully', 'success');
    } else {
      await apiRequest('/admin/tables', { method: 'POST', body: JSON.stringify(payload) });
      showToast('Table created successfully', 'success');
    }
    tableModal.hidden = true;
    await loadTables();
  } catch (err) {
    showToast(err.message, 'error');
  }
});

async function regenerateTableQR(id) {
  try {
    await apiRequest(`/admin/tables/${id}/regenerate-qr`, { method: 'POST' });
    showToast('New QR code generated successfully', 'success');
    await loadTables();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function deleteTable(id) {
  try {
    await apiRequest(`/admin/tables/${id}`, { method: 'DELETE' });
    showToast('Table deleted successfully', 'success');
    await loadTables();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

// Initial load
loadTables();
