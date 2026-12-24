import { apiClient } from './client.js';

/**
 * Calls the live FastAPI + SQLite health endpoint and measures round-trip latency.
 */
export async function fetchHealthStatus() {
  const startedAt = performance.now();
  const response = await apiClient.get('/health');
  const latencyMs = Math.round(performance.now() - startedAt);
  return {
    ...response.data,
    latencyMs,
  };
}
