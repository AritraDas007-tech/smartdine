import { apiRequest } from '../shared/api.js';
import { setTokens, setCurrentUser, isAuthenticated } from '../shared/auth.js';
import { setLoading } from '../shared/utils.js';

const loginForm = document.getElementById('login-form');
const emailInput = document.getElementById('email');
const passwordInput = document.getElementById('password');
const errorEl = document.getElementById('login-error');
const loginBtn = document.getElementById('btn-login');

// If already logged in, redirect to dashboard
if (isAuthenticated()) {
  window.location.href = 'dashboard.html';
}

// Quick demo account autofill buttons
document.querySelectorAll('.btn-demo-fill').forEach((btn) => {
  btn.addEventListener('click', () => {
    emailInput.value = btn.getAttribute('data-email');
    passwordInput.value = 'Password123!';
    errorEl.hidden = true;
  });
});

loginForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  errorEl.hidden = true;
  setLoading(loginBtn, true, 'Signing In...');

  try {
    const payload = {
      email: emailInput.value.trim(),
      password: passwordInput.value,
    };

    const tokenData = await apiRequest('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    });

    setTokens(tokenData.access_token, tokenData.refresh_token);

    // Fetch user profile
    const userProfile = await apiRequest('/auth/me');
    setCurrentUser(userProfile);

    // Redirect based on staff role
    const role = userProfile.role;
    if (role === 'chef') {
      window.location.href = '/kitchen/index.html';
    } else if (role === 'waiter') {
      window.location.href = '/waiter/index.html';
    } else if (role === 'cashier') {
      window.location.href = '/cashier/index.html';
    } else {
      window.location.href = 'dashboard.html';
    }
  } catch (err) {
    errorEl.textContent = err.message || 'Login failed. Please check your credentials.';
    errorEl.hidden = false;
  } finally {
    setLoading(loginBtn, false, 'Sign In');
  }
});
