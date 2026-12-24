import { useCallback, useEffect, useState } from 'react';
import { fetchHealthStatus } from '../api/health.js';

export function useHealthCheck({ autoCheck = true } = {}) {
  const [status, setStatus] = useState('checking'); // 'checking' | 'connected' | 'error'
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [lastChecked, setLastChecked] = useState(null);

  const check = useCallback(async () => {
    setStatus('checking');
    setError(null);
    try {
      const result = await fetchHealthStatus();
      setData(result);
      setStatus(result.status === 'ok' ? 'connected' : 'error');
      setLastChecked(new Date());
    } catch (err) {
      setData(null);
      setError(err);
      setStatus('error');
      setLastChecked(new Date());
    }
  }, []);

  useEffect(() => {
    if (autoCheck) {
      check();
    }
  }, [autoCheck, check]);

  return { status, data, error, lastChecked, refresh: check };
}
