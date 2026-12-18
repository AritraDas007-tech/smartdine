/**
 * SmartDine AI - Shared Native WebSocket Client
 * Supports JWT/session authentication, automatic reconnection with backoff,
 * heartbeat pings, event subscription/dispatch, and graceful error/disconnect handling.
 */

const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
const DEFAULT_WS_BASE_URL = `${wsProtocol}//${window.location.host}`;
const DEFAULT_HEARTBEAT_MS = 25000;
const BASE_RECONNECT_DELAY_MS = 1000;
const MAX_RECONNECT_DELAY_MS = 30000;

/**
 * Resolves the default auth token from localStorage.
 * Staff pages use `smartdine_access_token`; customer pages use `smartdine_session_token`.
 * @param {'staff'|'customer'} [authMode='staff']
 * @returns {string|null}
 */
function resolveDefaultToken(authMode = 'staff') {
  if (authMode === 'customer') {
    return (
      localStorage.getItem('smartdine_session_token') ||
      localStorage.getItem('sessionToken')
    );
  }
  return localStorage.getItem('smartdine_access_token');
}

export class SmartDineWebSocket {
  /**
   * @param {string} path - WebSocket path (e.g. '/ws/kitchen', '/ws/waiter', '/ws/customer')
   * @param {object} [options]
   * @param {'staff'|'customer'} [options.authMode='staff']
   * @param {() => string|null} [options.getToken]
   * @param {string} [options.baseUrl]
   * @param {boolean} [options.autoConnect=true]
   * @param {boolean} [options.autoReconnect=true]
   * @param {number} [options.heartbeatMs=25000]
   * @param {(event: Event) => void} [options.onOpen]
   * @param {(event: CloseEvent) => void} [options.onClose]
   * @param {(error: Event|Error) => void} [options.onError]
   */
  constructor(path, options = {}) {
    this.path = path;
    this.authMode = options.authMode || 'staff';
    this.getToken = options.getToken || (() => resolveDefaultToken(this.authMode));
    this.baseUrl = options.baseUrl || DEFAULT_WS_BASE_URL;
    this.autoReconnect = options.autoReconnect !== false;
    this.heartbeatMs = options.heartbeatMs ?? DEFAULT_HEARTBEAT_MS;
    this.onOpen = options.onOpen || null;
    this.onClose = options.onClose || null;
    this.onError = options.onError || null;

    this.socket = null;
    this.listeners = new Map();
    this.reconnectAttempts = 0;
    this.reconnectTimerId = null;
    this.heartbeatTimerId = null;
    this.manuallyClosed = false;

    if (options.autoConnect !== false) {
      this.connect();
    }
  }

  /**
   * Builds the authenticated WebSocket URL with `?token=...`.
   * @returns {string}
   */
  buildUrl() {
    const base = this.path.startsWith('ws') ? this.path : `${this.baseUrl}${this.path}`;
    const token = this.getToken();
    if (!token) {
      return base;
    }
    const separator = base.includes('?') ? '&' : '?';
    return `${base}${separator}token=${encodeURIComponent(token)}`;
  }

  /**
   * Opens a WebSocket connection if not already open or connecting.
   */
  connect() {
    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN ||
        this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    const token = this.getToken();
    if (!token) {
      const authErr = new Error('Missing authentication token for WebSocket connection.');
      if (this.onError) this.onError(authErr);
      this.dispatch('error', { message: authErr.message });
      return;
    }

    this.manuallyClosed = false;
    this.clearReconnectTimer();

    try {
      this.socket = new WebSocket(this.buildUrl());
    } catch (err) {
      if (this.onError) this.onError(err);
      this.scheduleReconnect();
      return;
    }

    this.socket.addEventListener('open', (event) => {
      this.reconnectAttempts = 0;
      this.startHeartbeat();
      if (this.onOpen) this.onOpen(event);
      this.dispatch('connected', { path: this.path });
    });

    this.socket.addEventListener('message', (event) => {
      let payload = event.data;
      try {
        payload = JSON.parse(event.data);
      } catch (_) {
        // Keep raw payload when non-JSON
      }

      if (payload && typeof payload === 'object' && payload.event) {
        if (payload.event === 'pong') {
          return;
        }
        this.dispatch(payload.event, payload.data, payload);
      } else {
        this.dispatch('message', payload, payload);
      }
    });

    this.socket.addEventListener('error', (event) => {
      if (this.onError) this.onError(event);
      this.dispatch('error', { event });
    });

    this.socket.addEventListener('close', (event) => {
      this.stopHeartbeat();
      this.socket = null;
      if (this.onClose) this.onClose(event);
      this.dispatch('disconnected', { code: event.code, reason: event.reason });

      // Code 1008 indicates auth/policy rejection; do not reconnect endlessly with invalid token
      if (!this.manuallyClosed && this.autoReconnect && event.code !== 1008) {
        this.scheduleReconnect();
      }
    });
  }

  /**
   * Subscribes to a specific event name (or '*' for all events).
   * Returns an unsubscribe function.
   * @param {string} eventName
   * @param {(data: any, envelope?: any) => void} handler
   * @returns {() => void}
   */
  subscribe(eventName, handler) {
    if (!this.listeners.has(eventName)) {
      this.listeners.set(eventName, new Set());
    }
    this.listeners.get(eventName).add(handler);

    return () => this.unsubscribe(eventName, handler);
  }

  /**
   * Alias for subscribe().
   */
  on(eventName, handler) {
    return this.subscribe(eventName, handler);
  }

  /**
   * Removes an event listener.
   * @param {string} eventName
   * @param {Function} handler
   */
  unsubscribe(eventName, handler) {
    const handlers = this.listeners.get(eventName);
    if (!handlers) return;
    handlers.delete(handler);
    if (handlers.size === 0) {
      this.listeners.delete(eventName);
    }
  }

  /**
   * Alias for unsubscribe().
   */
  off(eventName, handler) {
    this.unsubscribe(eventName, handler);
  }

  /**
   * Dispatches an event to registered listeners and wildcard '*' listeners.
   */
  dispatch(eventName, data, rawEnvelope = null) {
    const specific = this.listeners.get(eventName);
    if (specific) {
      specific.forEach((handler) => {
        try {
          handler(data, rawEnvelope);
        } catch (err) {
          console.error(`[SmartDineWS] Listener error for "${eventName}":`, err);
        }
      });
    }

    if (eventName !== '*') {
      const wildcard = this.listeners.get('*');
      if (wildcard) {
        wildcard.forEach((handler) => {
          try {
            handler({ event: eventName, data, raw: rawEnvelope });
          } catch (err) {
            console.error('[SmartDineWS] Wildcard listener error:', err);
          }
        });
      }
    }
  }

  /**
   * Sends a JSON payload or string over the active socket.
   * @param {object|string} data
   * @returns {boolean}
   */
  send(data) {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) {
      return false;
    }
    const serialized = typeof data === 'string' ? data : JSON.stringify(data);
    this.socket.send(serialized);
    return true;
  }

  startHeartbeat() {
    this.stopHeartbeat();
    if (this.heartbeatMs <= 0) return;

    this.heartbeatTimerId = window.setInterval(() => {
      this.send({ type: 'ping' });
    }, this.heartbeatMs);
  }

  stopHeartbeat() {
    if (this.heartbeatTimerId !== null) {
      window.clearInterval(this.heartbeatTimerId);
      this.heartbeatTimerId = null;
    }
  }

  scheduleReconnect() {
    this.clearReconnectTimer();
    const delay = Math.min(
      BASE_RECONNECT_DELAY_MS * Math.pow(2, this.reconnectAttempts),
      MAX_RECONNECT_DELAY_MS
    );
    this.reconnectAttempts += 1;

    this.reconnectTimerId = window.setTimeout(() => {
      this.connect();
    }, delay);
  }

  clearReconnectTimer() {
    if (this.reconnectTimerId !== null) {
      window.clearTimeout(this.reconnectTimerId);
      this.reconnectTimerId = null;
    }
  }

  /**
   * Gracefully closes the WebSocket and disables automatic reconnection.
   */
  disconnect() {
    this.manuallyClosed = true;
    this.clearReconnectTimer();
    this.stopHeartbeat();
    if (this.socket) {
      try {
        this.socket.close(1000, 'Client disconnected');
      } catch (_) {
        // Ignore close errors on already-closed sockets
      }
      this.socket = null;
    }
  }
}

/**
 * Factory helper for creating an authenticated, auto-reconnecting WebSocket client.
 * @param {string} path
 * @param {object} [options]
 * @returns {SmartDineWebSocket}
 */
export function createWebSocketClient(path, options = {}) {
  return new SmartDineWebSocket(path, options);
}

/**
 * Backward-compatible helper for legacy callers.
 */
export function createWebSocketConnection(path, onMessage, onError) {
  const client = new SmartDineWebSocket(path, {
    onError,
  });
  if (onMessage) {
    client.subscribe('*', (payload) => onMessage(payload.raw || payload));
  }
  return client;
}
