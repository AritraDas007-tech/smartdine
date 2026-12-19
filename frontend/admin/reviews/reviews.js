/**
 * SmartDine AI - Admin Review Management
 */
import { apiRequest } from '../../shared/api.js';
import { requireAuth, logout } from '../../shared/auth.js';
import { escapeHtml, formatDateTime, showToast } from '../../shared/utils.js';

const currentUser = requireAuth(['owner', 'manager']);

const userDisplayNameEl = document.getElementById('user-display-name');
const userRoleBadgeEl = document.getElementById('user-role-badge');
const btnLogout = document.getElementById('btn-logout');
const errorEl = document.getElementById('reviews-error');

const statAvgEl = document.getElementById('stat-avg-rating');
const statTotalEl = document.getElementById('stat-total-reviews');
const statSkippedEl = document.getElementById('stat-total-skipped');
const statRateEl = document.getElementById('stat-review-rate');
const distEl = document.getElementById('rating-distribution');
const scopeLabelEl = document.getElementById('restaurant-scope-label');

const filterRatingEl = document.getElementById('filter-rating');
const filterSkippedEl = document.getElementById('filter-skipped');
const filterStartEl = document.getElementById('filter-start-date');
const filterEndEl = document.getElementById('filter-end-date');
const btnApplyFilters = document.getElementById('btn-apply-filters');

const emptyEl = document.getElementById('reviews-empty');
const listEl = document.getElementById('reviews-list');

function renderSummary(summary) {
  statAvgEl.textContent = `${Number(summary.average_rating || 0).toFixed(2)} ★`;
  statTotalEl.textContent = String(summary.total_reviews ?? 0);
  statSkippedEl.textContent = String(summary.total_skipped ?? 0);
  statRateEl.textContent = `${Number(summary.review_rate || 0).toFixed(2)}%`;

  const dist = summary.rating_distribution || {};
  const maxCount = Math.max(1, ...[1, 2, 3, 4, 5].map((r) => Number(dist[r] || 0)));

  distEl.innerHTML = [5, 4, 3, 2, 1]
    .map((star) => {
      const cnt = Number(dist[star] || 0);
      const pct = cnt > 0 ? Math.max(4, Math.round((cnt / maxCount) * 100)) : 0;
      return `
        <div class="dist-row">
          <span>${star} ★</span>
          <div class="dist-track"><div class="dist-fill" style="width: ${pct}%;"></div></div>
          <span>${cnt}</span>
        </div>
      `;
    })
    .join('');
}

function renderReviews(reviews) {
  if (!reviews || reviews.length === 0) {
    listEl.innerHTML = '';
    emptyEl.hidden = false;
    return;
  }

  emptyEl.hidden = true;
  listEl.innerHTML = reviews
    .map((r) => {
      const badgeHtml = r.skipped
        ? '<span class="badge badge-pending">Skipped</span>'
        : `<span class="stars-text">${'★'.repeat(r.rating || 0)}${'☆'.repeat(5 - (r.rating || 0))}</span>`;
      const commentHtml = r.comment
        ? `<p class="review-comment">${escapeHtml(r.comment)}</p>`
        : '';

      return `
        <article class="review-item">
          <div class="review-item-top">
            <div>
              ${badgeHtml}
              <span class="review-meta">Order #${escapeHtml(r.order_number || r.order_id)} • Table ${escapeHtml(r.table_number || '-')}</span>
            </div>
            <button type="button" class="btn btn-danger btn-sm" data-delete-review-id="${r.id}">Delete</button>
          </div>
          ${commentHtml}
          <div class="review-meta">${escapeHtml(r.customer_name || 'Guest')} • ${escapeHtml(formatDateTime(r.created_at))}</div>
        </article>
      `;
    })
    .join('');
}

async function loadAll() {
  errorEl.hidden = true;
  const params = new URLSearchParams();
  if (filterRatingEl.value) params.set('rating', filterRatingEl.value);
  if (filterSkippedEl.value) params.set('skipped', filterSkippedEl.value);
  if (filterStartEl.value) params.set('start_date', filterStartEl.value);
  if (filterEndEl.value) params.set('end_date', filterEndEl.value);

  const qs = params.toString() ? `?${params.toString()}` : '';

  try {
    const [summary, reviews] = await Promise.all([
      apiRequest('/reviews/summary'),
      apiRequest(`/reviews${qs}`),
    ]);
    renderSummary(summary);
    renderReviews(reviews);
  } catch (err) {
    errorEl.textContent = err.message || 'Failed to load reviews.';
    errorEl.hidden = false;
  }
}

listEl.addEventListener('click', async (e) => {
  const btn = e.target.closest('button[data-delete-review-id]');
  if (!btn) return;
  const id = btn.getAttribute('data-delete-review-id');
  btn.disabled = true;
  try {
    await apiRequest(`/reviews/${id}`, { method: 'DELETE' });
    showToast('Review deleted', 'info');
    await loadAll();
  } catch (err) {
    showToast(err.message || 'Could not delete review', 'error');
    btn.disabled = false;
  }
});

if (currentUser) {
  userDisplayNameEl.textContent = currentUser.full_name || currentUser.email;
  userRoleBadgeEl.textContent = (currentUser.role || 'owner').toUpperCase();
  scopeLabelEl.textContent = `Restaurant #${currentUser.restaurant_id}`;
  btnLogout.addEventListener('click', logout);
  btnApplyFilters.addEventListener('click', loadAll);

  loadAll();
}
