import { authApiClient } from './client.js';

/**
 * Fetch persisted per-user RAG settings and safe read-only environment metadata.
 */
export async function fetchUserSettings() {
  const response = await authApiClient.get('/settings');
  return response.data;
}

/**
 * Persist updated RAG pipeline settings to SQLite via PUT /api/settings.
 */
export async function saveUserSettings(payload) {
  const response = await authApiClient.put('/settings', payload);
  return response.data;
}
