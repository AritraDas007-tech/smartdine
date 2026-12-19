/**
 * SmartDine AI - Customer Review & Skip Flow
 */
import { publicRequest } from '../../shared/api.js';
import { setLoading } from '../../shared/utils.js';

const reviewCardEl = document.getElementById('review-card');
const thankYouCardEl = document.getElementById('thank-you-card');
const errorEl = document.getElementById('review-error');
const reviewForm = document.getElementById('review-form');
const starButtons = document.querySelectorAll('.star-btn[data-rating]');
const ratingLabelEl = document.getElementById('rating-label');
const commentInputEl = document.getElementById('review-comment');
const charCounterEl = document.getElementById('char-counter');
const submitBtn = document.getElementById('btn-submit-review');
const skipBtn = document.getElementById('btn-skip-review');

const RATING_LABELS = {
  1: 'Poor (1/5)',
  2: 'Fair (2/5)',
  3: 'Good (3/5)',
  4: 'Very Good (4/5)',
  5: 'Excellent (5/5)',
};

let selectedRating = 0;
let targetOrderId = null;

function endCustomerSession() {
  localStorage.removeItem('smartdine_session_token');
  localStorage.removeItem('smartdine_session_meta');
  localStorage.removeItem('smartdine_cart');
}

function showThankYou() {
  endCustomerSession();
  reviewCardEl.hidden = true;
  thankYouCardEl.hidden = false;
}

function updateStars(rating) {
  selectedRating = rating;
  starButtons.forEach((btn) => {
    const val = Number(btn.getAttribute('data-rating'));
    btn.classList.toggle('active', val <= rating);
  });
  ratingLabelEl.textContent = RATING_LABELS[rating] || 'Tap a star to rate';
}

async function resolveTargetOrderId() {
  const params = new URLSearchParams(window.location.search);
  const paramId = Number(params.get('order_id'));
  if (paramId > 0) {
    targetOrderId = paramId;
    return;
  }

  try {
    const orders = await publicRequest('/public/orders');
    const completed = (Array.isArray(orders) ? orders : []).find((o) => o.status === 'COMPLETED');
    if (completed) {
      targetOrderId = completed.order_id;
    }
  } catch (_) {
    // Handled on submit/skip if missing
  }
}

if (!localStorage.getItem('smartdine_session_token')) {
  window.location.href = '../index.html';
} else {
  resolveTargetOrderId();

  starButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      errorEl.hidden = true;
      updateStars(Number(btn.getAttribute('data-rating')));
    });
  });

  commentInputEl.addEventListener('input', () => {
    const len = commentInputEl.value.length;
    charCounterEl.textContent = `${len} / 500`;
  });

  reviewForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    errorEl.hidden = true;

    if (!targetOrderId) {
      errorEl.textContent = 'No completed order found to review.';
      errorEl.hidden = false;
      return;
    }
    if (selectedRating < 1 || selectedRating > 5) {
      errorEl.textContent = 'Please select a star rating (1 to 5) or click Skip.';
      errorEl.hidden = false;
      return;
    }

    setLoading(submitBtn, true, 'Submit Review');
    try {
      await publicRequest('/reviews', {
        method: 'POST',
        body: JSON.stringify({
          order_id: targetOrderId,
          rating: selectedRating,
          comment: commentInputEl.value.trim() || null,
        }),
      });
      showThankYou();
    } catch (err) {
      errorEl.textContent = err.message || 'Could not submit review.';
      errorEl.hidden = false;
      setLoading(submitBtn, false, 'Submit Review');
    }
  });

  skipBtn.addEventListener('click', async () => {
    errorEl.hidden = true;
    if (!targetOrderId) {
      showThankYou();
      return;
    }

    skipBtn.disabled = true;
    try {
      await publicRequest('/reviews/skip', {
        method: 'POST',
        body: JSON.stringify({ order_id: targetOrderId }),
      });
      showThankYou();
    } catch (err) {
      errorEl.textContent = err.message || 'Could not skip review.';
      errorEl.hidden = false;
      skipBtn.disabled = false;
    }
  });
}
