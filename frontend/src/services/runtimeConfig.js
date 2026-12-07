const configuredOrigin = String(
  import.meta.env.VITE_API_URL || ''
).trim().replace(/\/+$/, '');

export const API_ORIGIN =
  configuredOrigin ||
  (import.meta.env.DEV ? 'http://localhost:3000' : '');

export const API_BASE_URL = `${API_ORIGIN}/api`;

export const SOCKET_ORIGIN =
  API_ORIGIN || window.location.origin;
