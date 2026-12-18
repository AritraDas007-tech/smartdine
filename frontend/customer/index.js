import { fetchHealth, publicRequest } from '../shared/api.js';
import { escapeHtml, formatDateTime } from '../shared/utils.js';

const welcomeTitleEl = document.getElementById('welcome-title');
const welcomeSubtitleEl = document.getElementById('welcome-subtitle');
const sessionLoadingEl = document.getElementById('session-loading');
const sessionInfoEl = document.getElementById('session-info');
const sessionRestaurantEl = document.getElementById('session-restaurant');
const sessionTableEl = document.getElementById('session-table');
const sessionErrorEl = document.getElementById('session-error');
const noQrGuideEl = document.getElementById('no-qr-guide');

const apiStatusEl = document.getElementById('api-status');
const dbStatusEl = document.getElementById('db-status');
const serviceNameEl = document.getElementById('service-name');
const serviceEnvEl = document.getElementById('service-env');
const lastCheckedEl = document.getElementById('last-checked');
const errorMsgEl = document.getElementById('error-message');
const refreshBtn = document.getElementById('btn-refresh');

async function startQrSession(qrToken) {
  sessionLoadingEl.hidden = false;
  sessionErrorEl.hidden = true;
  noQrGuideEl.hidden = true;
  welcomeSubtitleEl.textContent = 'Validating your table QR code...';

  try {
    const resolved = await publicRequest(`/public/resolve-table?t=${encodeURIComponent(qrToken)}`);
    sessionRestaurantEl.textContent = resolved.restaurant_name;
    sessionTableEl.textContent = resolved.table_number;
    welcomeSubtitleEl.textContent = `Table ${resolved.table_number} verified. Starting session...`;

    const data = await publicRequest('/public/sessions', {
      method: 'POST',
      body: JSON.stringify({ qr_token: qrToken }),
    });

    localStorage.setItem('smartdine_session_token', data.session_token);
    localStorage.setItem(
      'smartdine_session_meta',
      JSON.stringify({
        restaurant_name: data.restaurant_name,
        table_number: data.table_number,
        expires_at: data.expires_at,
      })
    );

    welcomeTitleEl.textContent = 'Table Connected';
    welcomeSubtitleEl.textContent = 'Opening the menu for your table...';
    sessionRestaurantEl.textContent = data.restaurant_name;
    sessionTableEl.textContent = data.table_number;
    sessionInfoEl.hidden = false;

    window.setTimeout(() => {
      window.location.href = 'menu.html';
    }, 600);
  } catch (err) {
    welcomeTitleEl.textContent = 'Invalid or Expired QR';
    welcomeSubtitleEl.textContent = 'We could not start a table session.';
    sessionErrorEl.textContent = err.message || 'Please scan a valid table QR code or ask staff for help.';
    sessionErrorEl.hidden = false;
  } finally {
    sessionLoadingEl.hidden = true;
  }
}

function showExistingOrNoQrState() {
  const existingToken = localStorage.getItem('smartdine_session_token');
  const metaRaw = localStorage.getItem('smartdine_session_meta');

  if (existingToken && metaRaw) {
    try {
      const meta = JSON.parse(metaRaw);
      welcomeTitleEl.textContent = 'Welcome Back';
      welcomeSubtitleEl.textContent = 'Your table session is active.';
      sessionRestaurantEl.textContent = meta.restaurant_name || 'SmartDine Restaurant';
      sessionTableEl.textContent = meta.table_number || '-';
      sessionInfoEl.hidden = false;
      return;
    } catch (_) {
      // Fall through to QR guide
    }
  }

  welcomeTitleEl.textContent = 'Welcome to SmartDine';
  welcomeSubtitleEl.textContent = 'Ready to order from your table.';
  noQrGuideEl.hidden = false;
}

async function checkHealth() {
  refreshBtn.disabled = true;
  errorMsgEl.hidden = true;
  apiStatusEl.textContent = 'Checking...';
  apiStatusEl.className = 'badge badge-pending';

  try {
    const data = await fetchHealth();
    apiStatusEl.textContent = data.status || 'OK';
    apiStatusEl.className = data.status === 'ok' ? 'badge badge-success' : 'badge badge-error';

    dbStatusEl.textContent = data.database || 'Unknown';
    dbStatusEl.className = data.database === 'connected' ? 'badge badge-success' : 'badge badge-error';

    serviceNameEl.innerHTML = escapeHtml(data.service || 'SmartDine AI');
    serviceEnvEl.innerHTML = escapeHtml(data.environment || 'development');
    lastCheckedEl.innerHTML = escapeHtml(formatDateTime(new Date()));
  } catch (err) {
    apiStatusEl.textContent = 'Offline';
    apiStatusEl.className = 'badge badge-error';
    dbStatusEl.textContent = 'Unavailable';
    dbStatusEl.className = 'badge badge-error';

    errorMsgEl.textContent = `Connection error: ${err.message}. Make sure the FastAPI server is running.`;
    errorMsgEl.hidden = false;
    lastCheckedEl.innerHTML = escapeHtml(formatDateTime(new Date()));
  } finally {
    refreshBtn.disabled = false;
  }
}

window.addEventListener('DOMContentLoaded', () => {
  const params = new URLSearchParams(window.location.search);
  const qrToken = params.get('t');

  if (qrToken) {
    startQrSession(qrToken);
  } else {
    showExistingOrNoQrState();
  }

  checkHealth();
});

refreshBtn.addEventListener('click', checkHealth);
