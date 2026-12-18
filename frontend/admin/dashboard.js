import { requireAuth, logout } from '../shared/auth.js';
import { escapeHtml } from '../shared/utils.js';

const user = requireAuth();

if (user) {
  document.getElementById('user-display-name').textContent = user.full_name;
  document.getElementById('user-role-badge').textContent = user.role.toUpperCase();
  document.getElementById('greeting-name').innerHTML = escapeHtml(user.full_name);
}

document.getElementById('btn-logout').addEventListener('click', logout);
