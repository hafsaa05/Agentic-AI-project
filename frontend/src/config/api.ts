/**
 * API base URL for the backend.
 *
 * Empty string (default) = same-origin relative paths — used when frontend
 * and backend are served from one container (current Cloud Run setup).
 * Set VITE_API_BASE_URL when frontend (Vercel) and backend (DigitalOcean)
 * live on different origins, e.g. VITE_API_BASE_URL=https://api.sirjee.com
 */
const RAW_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').toString().trim();
export const API_BASE = RAW_BASE.replace(/\/+$/, '');

/** Build an API URL from a `/api/...` path — absolute if VITE_API_BASE_URL is set. */
export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

/** Build a ws(s):// URL from a `/ws/...` path, mirroring the API origin. */
export function wsUrl(path: string): string {
  if (API_BASE) {
    return `${API_BASE.replace(/^http/, 'ws')}${path}`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}${path}`;
}
