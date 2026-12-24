import { authApiClient } from './client.js';

/**
 * Fetch real SQLite dashboard analytics, usage trends, and recent activity.
 */
export async function fetchDashboardStats({ days = 14 } = {}) {
  const response = await authApiClient.get('/dashboard/stats', { params: { days } });
  return response.data;
}
