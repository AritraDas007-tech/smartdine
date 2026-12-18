/**
 * SmartDine AI - Shared Authentication Helpers
 */

export function getAccessToken() {
  return localStorage.getItem('smartdine_access_token');
}

export function getRefreshToken() {
  return localStorage.getItem('smartdine_refresh_token');
}

export function setTokens(accessToken, refreshToken) {
  localStorage.setItem('smartdine_access_token', accessToken);
  localStorage.setItem('smartdine_refresh_token', refreshToken);
}

export function getCurrentUser() {
  const userJson = localStorage.getItem('smartdine_user');
  if (!userJson) return null;
  try {
    return JSON.parse(userJson);
  } catch (_) {
    return null;
  }
}

export function setCurrentUser(user) {
  localStorage.setItem('smartdine_user', JSON.stringify(user));
}

export function isAuthenticated() {
  return Boolean(getAccessToken());
}

export function logout() {
  localStorage.removeItem('smartdine_access_token');
  localStorage.removeItem('smartdine_refresh_token');
  localStorage.removeItem('smartdine_user');
  window.location.href = '/admin/login.html';
}

/**
 * Protects an admin page by verifying user is authenticated and has allowed role.
 * @param {string[]} [allowedRoles] - Optional list of required roles
 * @returns {object|null}
 */
export function requireAuth(allowedRoles = []) {
  if (!isAuthenticated()) {
    window.location.href = '/admin/login.html';
    return null;
  }

  const user = getCurrentUser();
  if (!user) {
    window.location.href = '/admin/login.html';
    return null;
  }

  if (allowedRoles.length > 0 && !allowedRoles.includes(user.role)) {
    alert(`Access Denied: Your role (${user.role}) does not have permission to view this page.`);
    window.location.href = '/admin/dashboard.html';
    return null;
  }

  return user;
}
