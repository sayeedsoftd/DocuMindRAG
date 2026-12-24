import { Badge } from './Badge.jsx';

export function EmptyState({
  icon: Icon,
  title,
  description,
  stage,
  action,
  className = '',
}) {
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300/90 bg-slate-50/60 px-6 py-12 text-center dark:border-slate-700/80 dark:bg-[#0D121D]/70 ${className}`}
    >
      {Icon && (
        <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl border border-slate-200 bg-white text-brand-600 shadow-xs dark:border-slate-800 dark:bg-[#151B2B] dark:text-brand-400">
          <Icon className="h-5 w-5" />
        </div>
      )}
      {stage && (
        <Badge tone="brand" className="mb-3">
          {stage}
        </Badge>
      )}
      <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">{title}</h3>
      {description && (
        <p className="mt-2 max-w-md text-sm leading-relaxed text-slate-500 dark:text-slate-400">
          {description}
        </p>
      )}
      {action && <div className="mt-5 flex flex-wrap items-center justify-center gap-2">{action}</div>}
    </div>
  );
}
