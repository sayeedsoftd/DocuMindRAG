import { authApiClient, performTokenRefresh, setAccessToken } from './client.js';

/**
 * Registers a new user via POST /api/auth/register and stores the returned access token in memory.
 */
export async function registerUser({ fullName, email, password }) {
  const response = await authApiClient.post('/auth/register', {
    full_name: fullName,
    email,
    password,
  });
  setAccessToken(response.data.access_token);
  return response.data;
}

/**
 * Authenticates via POST /api/auth/login and stores the returned access token in memory.
 */
export async function loginUser({ email, password }) {
  const response = await authApiClient.post('/auth/login', {
    email,
    password,
  });
  setAccessToken(response.data.access_token);
  return response.data;
}

/**
 * Silently restores/rotates session using the HttpOnly refresh cookie via POST /api/auth/refresh.
 */
export async function refreshAuthSession() {
  return performTokenRefresh();
}

/**
 * Revokes the current session server-side via POST /api/auth/logout and clears the in-memory token.
 */
export async function logoutUser() {
  try {
    await authApiClient.post('/auth/logout');
  } finally {
    setAccessToken(null);
  }
}

/**
 * Fetches the authenticated user's profile via GET /api/auth/me.
 */
export async function fetchCurrentUser() {
  const response = await authApiClient.get('/auth/me');
  return response.data;
}

/**
 * Updates the authenticated user's profile via PUT /api/auth/profile.
 */
export async function updateUserProfile(payload) {
  const response = await authApiClient.put('/auth/profile', payload);
  return response.data;
}

/**
 * Changes the authenticated user's password via POST /api/auth/change-password.
 */
export async function changePassword({ currentPassword, newPassword }) {
  const response = await authApiClient.post('/auth/change-password', {
    current_password: currentPassword,
    new_password: newPassword,
  });
  return response.data;
}
