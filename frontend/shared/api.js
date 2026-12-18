/**
 * SmartDine AI - Shared API helper for REST endpoints
 * Includes automatic 401 token refresh interception and retry logic
 */

export const API_BASE_URL = 'http://127.0.0.1:8000';

let isRefreshing = false;
let refreshSubscribers = [];

function subscribeTokenRefresh(cb) {
  refreshSubscribers.push(cb);
}

function onRefreshed(token) {
  refreshSubscribers.forEach((cb) => cb(token));
  refreshSubscribers = [];
}

/**
 * Generic Fetch API wrapper with JSON parsing, auth header injection,
 * and automatic 401 token refresh retry.
 * @param {string} endpoint - API route (e.g. '/admin/menu-items')
 * @param {RequestInit} [options={}] - Fetch configuration options
 * @returns {Promise<any>}
 */
export async function apiRequest(endpoint, options = {}) {
  const url = endpoint.startsWith('http') ? endpoint : `${API_BASE_URL}${endpoint}`;
  const accessToken = localStorage.getItem('smartdine_access_token');

  const defaultHeaders = {
    'Accept': 'application/json',
  };

  // Only set Content-Type to JSON if body is NOT FormData
  if (options.body && !(options.body instanceof FormData)) {
    defaultHeaders['Content-Type'] = 'application/json';
  }

  if (accessToken) {
    defaultHeaders['Authorization'] = `Bearer ${accessToken}`;
  }

  const config = {
    ...options,
    headers: {
      ...defaultHeaders,
      ...options.headers,
    },
  };

  const response = await fetch(url, config);

  // If 401 Unauthorized, attempt refresh token flow once
  if (response.status === 401 && !options._retry && !endpoint.includes('/auth/')) {
    const refreshToken = localStorage.getItem('smartdine_refresh_token');
    if (refreshToken) {
      if (!isRefreshing) {
        isRefreshing = true;
        try {
          const refreshResp = await fetch(`${API_BASE_URL}/auth/refresh`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
            body: JSON.stringify({ refresh_token: refreshToken }),
          });

          if (refreshResp.ok) {
            const data = await refreshResp.json();
            localStorage.setItem('smartdine_access_token', data.access_token);
            localStorage.setItem('smartdine_refresh_token', data.refresh_token);
            isRefreshing = false;
            onRefreshed(data.access_token);
          } else {
            isRefreshing = false;
            localStorage.removeItem('smartdine_access_token');
            localStorage.removeItem('smartdine_refresh_token');
            localStorage.removeItem('smartdine_user');
            if (window.location.pathname.includes('/admin/') && !window.location.pathname.includes('login.html')) {
              window.location.href = '/admin/login.html';
            }
            throw new Error('Session expired. Please log in again.');
          }
        } catch (err) {
          isRefreshing = false;
          throw err;
        }
      }

      // Return a promise that resolves with retrying the request once token is refreshed
      return new Promise((resolve, reject) => {
        subscribeTokenRefresh((newToken) => {
          options._retry = true;
          options.headers = {
            ...options.headers,
            'Authorization': `Bearer ${newToken}`,
          };
          resolve(apiRequest(endpoint, options));
        });
      });
    }
  }

  if (!response.ok) {
    let errorDetail = `HTTP ${response.status}: ${response.statusText}`;
    try {
      const errorJson = await response.json();
      if (errorJson && errorJson.detail) {
        if (typeof errorJson.detail === 'string') {
          errorDetail = errorJson.detail;
        } else if (Array.isArray(errorJson.detail)) {
          errorDetail = errorJson.detail.map((d) => d.msg || JSON.stringify(d)).join(', ');
        }
      }
    } catch (_) {
      // Retain HTTP status message
    }
    throw new Error(errorDetail);
  }

  // Handle empty or blob/raw responses
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    return response.json();
  }
  return response.blob();
}

/**
 * Fetch backend health status.
 */
export async function fetchHealth() {
  return apiRequest('/health');
}

/**
 * Customer-facing Fetch API wrapper using the table session JWT (`smartdine_session_token`).
 * Clears expired/invalid session tokens on 401 and throws a readable Error.
 * @param {string} endpoint - Public API route (e.g. '/public/menu')
 * @param {RequestInit} [options={}]
 * @returns {Promise<any>}
 */
export async function publicRequest(endpoint, options = {}) {
  const url = endpoint.startsWith('http') ? endpoint : `${API_BASE_URL}${endpoint}`;
  const sessionToken = localStorage.getItem('smartdine_session_token');

  const headers = {
    'Accept': 'application/json',
    ...(options.body && !(options.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
    ...(sessionToken ? { 'Authorization': `Bearer ${sessionToken}` } : {}),
    ...options.headers,
  };

  const response = await fetch(url, { ...options, headers });

  if (!response.ok) {
    if (response.status === 401 && !endpoint.includes('/public/sessions')) {
      localStorage.removeItem('smartdine_session_token');
      localStorage.removeItem('smartdine_session_meta');
    }
    let errorDetail = `HTTP ${response.status}: ${response.statusText}`;
    try {
      const errorJson = await response.json();
      if (errorJson && errorJson.detail) {
        errorDetail = typeof errorJson.detail === 'string'
          ? errorJson.detail
          : Array.isArray(errorJson.detail)
            ? errorJson.detail.map((d) => d.msg || JSON.stringify(d)).join(', ')
            : errorDetail;
      }
    } catch (_) {
      // Retain HTTP status message
    }
    const err = new Error(errorDetail);
    err.status = response.status;
    throw err;
  }

  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    return response.json();
  }
  return response.text();
}
