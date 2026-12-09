// API connection configuration.
//
// The browser calls same-origin paths under API_BASE_PATH. The Next.js server forwards them to
// the backend at BACKEND_INTERNAL_URL (server-side env var, default http://backend:8000; see
// next.config.ts), so the backend's address is never exposed to the browser and no CORS is needed.
export const API_BASE_PATH = "/api/v1";

// How often the dashboard refreshes system status, in milliseconds.
export const STATUS_REFRESH_MS = 15_000;
