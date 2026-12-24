export function StatusIndicator({ status = 'checking', label, latencyMs }) {
  const styles = {
    connected: {
      dot: 'bg-emerald-500',
      ring: 'border-emerald-200/80 bg-emerald-50/70 text-emerald-700 dark:border-emerald-500/25 dark:bg-emerald-500/10 dark:text-emerald-300',
      defaultLabel: 'API Connected',
    },
    checking: {
      dot: 'bg-amber-500 animate-pulse',
      ring: 'border-amber-200/80 bg-amber-50/70 text-amber-700 dark:border-amber-500/25 dark:bg-amber-500/10 dark:text-amber-300',
      defaultLabel: 'Checking API',
    },
    error: {
      dot: 'bg-rose-500',
      ring: 'border-rose-200/80 bg-rose-50/70 text-rose-700 dark:border-rose-500/25 dark:bg-rose-500/10 dark:text-rose-300',
      defaultLabel: 'API Offline',
    },
  };

  const current = styles[status] ?? styles.checking;

  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border px-2.5 py-1 text-xs font-medium ${current.ring}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${current.dot}`} />
      <span>{label ?? current.defaultLabel}</span>
      {typeof latencyMs === 'number' && status === 'connected' && (
        <span className="font-mono text-[10px] opacity-75">{latencyMs}ms</span>
      )}
    </span>
  );
}
