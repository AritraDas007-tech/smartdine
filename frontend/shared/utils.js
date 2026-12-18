/**
 * SmartDine AI - Shared DOM and text utilities
 */

/**
 * Escapes unsafe HTML characters to prevent XSS.
 * @param {string} str - Raw input string
 * @returns {string} - Escaped HTML string
 */
export function escapeHtml(str) {
  if (str === null || str === undefined) {
    return '';
  }
  const div = document.createElement('div');
  div.textContent = String(str);
  return div.innerHTML;
}

/**
 * Formats a Date object or ISO string to a readable format.
 * @param {string|Date} dateVal - Date to format
 * @returns {string} - Formatted date string
 */
export function formatDateTime(dateVal) {
  if (!dateVal) return '-';
  const d = new Date(dateVal);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

/**
 * Formats monetary amounts in INR format (₹240.00).
 * @param {number|string} amount
 * @returns {string}
 */
export function formatPrice(amount) {
  const num = Number(amount) || 0;
  return `₹${num.toFixed(2)}`;
}

/**
 * Displays a toast notification.
 * @param {string} message
 * @param {'success'|'error'|'info'} [type='info']
 */
export function showToast(message, type = 'info') {
  let toastContainer = document.getElementById('toast-container');
  if (!toastContainer) {
    toastContainer = document.createElement('div');
    toastContainer.id = 'toast-container';
    toastContainer.className = 'toast-container';
    document.body.appendChild(toastContainer);
  }

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.textContent = message;

  toastContainer.appendChild(toast);

  setTimeout(() => {
    toast.classList.add('toast-show');
  }, 10);

  setTimeout(() => {
    toast.classList.remove('toast-show');
    setTimeout(() => {
      toast.remove();
    }, 300);
  }, 3500);
}

/**
 * Sets button loading state.
 * @param {HTMLButtonElement} button
 * @param {boolean} isLoading
 * @param {string} defaultText
 */
export function setLoading(button, isLoading, defaultText = 'Submit') {
  if (!button) return;
  button.disabled = isLoading;
  button.textContent = isLoading ? 'Please wait...' : defaultText;
}

/**
 * Attaches modal close handlers:
 * - Elements with [data-close="modal-id"]
 * - Clicking the backdrop outside the modal content
 * - Pressing the Escape key
 */
export function setupModalHandlers() {
  document.querySelectorAll('[data-close]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const targetId = btn.getAttribute('data-close');
      const modal = targetId ? document.getElementById(targetId) : btn.closest('.modal-overlay');
      if (modal) modal.hidden = true;
    });
  });

  document.querySelectorAll('.modal-overlay').forEach((modal) => {
    modal.addEventListener('click', (e) => {
      if (e.target === modal) {
        modal.hidden = true;
      }
    });
  });

  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      document.querySelectorAll('.modal-overlay:not([hidden])').forEach((modal) => {
        modal.hidden = true;
      });
    }
  });
}
