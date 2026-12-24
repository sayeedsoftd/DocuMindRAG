import axios from 'axios';

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, '') || '/api/v1';

// Canonical /api base URL for /api/auth/* endpoints
const API_ROOT_URL = API_BASE_URL.replace(/\/v1$/, '') || '/api';

// Keep the short-lived access token in memory only (never localStorage) to prevent XSS theft.
// Persistence across page refreshes uses the HttpOnly refresh token cookie via POST /api/auth/refresh.
let inMemoryAccessToken = null;
let onUnauthorizedHandler = null;
let refreshPromise = null;

export function setAccessToken(token) {
  inMemoryAccessToken = token || null;
}

export function getAccessToken() {
  return inMemoryAccessToken;
}

export function registerUnauthorizedHandler(handler) {
  onUnauthorizedHandler = handler;
}

function normalizeError(error) {
  const serverError = error.response?.data?.error;
  return {
    status: error.response?.status ?? null,
    code: serverError?.code ?? (error.code === 'ECONNABORTED' ? 'TIMEOUT' : 'NETWORK_ERROR'),
    message:
      serverError?.message ??
      (error.response
        ? `Request failed with status ${error.response.status}.`
        : 'Unable to reach the backend API. Ensure FastAPI is running.'),
    details: serverError?.details ?? null,
    raw: error,
  };
}

function isAuthBypassUrl(url = '') {
  return (
    url.includes('/auth/login') ||
    url.includes('/auth/register') ||
    url.includes('/auth/refresh') ||
    url.includes('/auth/logout')
  );
}

async function performTokenRefresh() {
  if (!refreshPromise) {
    refreshPromise = axios
      .post(
        `${API_ROOT_URL}/auth/refresh`,
        {},
        {
          withCredentials: true,
          timeout: 10000,
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        }
      )
      .then((res) => {
        const nextToken = res.data?.access_token ?? null;
        setAccessToken(nextToken);
        return res.data;
      })
      .catch((err) => {
        setAccessToken(null);
        throw err;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

function attachInterceptors(instance) {
  instance.interceptors.request.use(
    (config) => {
      if (inMemoryAccessToken && !config.headers?.Authorization) {
        config.headers = config.headers ?? {};
        config.headers.Authorization = `Bearer ${inMemoryAccessToken}`;
      }
      return config;
    },
    (error) => Promise.reject(error)
  );

  instance.interceptors.response.use(
    (response) => response,
    async (error) => {
      const originalRequest = error.config;
      const status = error.response?.status;

      // Attempt a single silent refresh using the HttpOnly refresh cookie on 401
      if (
        status === 401 &&
        originalRequest &&
        !originalRequest._retry &&
        !isAuthBypassUrl(originalRequest.url)
      ) {
        originalRequest._retry = true;
        try {
          const refreshed = await performTokenRefresh();
          if (refreshed?.access_token) {
            originalRequest.headers = originalRequest.headers ?? {};
            originalRequest.headers.Authorization = `Bearer ${refreshed.access_token}`;
            return instance(originalRequest);
          }
        } catch {
          if (onUnauthorizedHandler) {
            onUnauthorizedHandler();
          }
        }
      }

      return Promise.reject(normalizeError(error));
    }
  );

  return instance;
}

export const apiClient = attachInterceptors(
  axios.create({
    baseURL: API_BASE_URL,
    timeout: 10000,
    withCredentials: true,
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
  })
);

export const authApiClient = attachInterceptors(
  axios.create({
    baseURL: API_ROOT_URL,
    timeout: 10000,
    withCredentials: true,
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
  })
);

export { API_BASE_URL, API_ROOT_URL, performTokenRefresh };
