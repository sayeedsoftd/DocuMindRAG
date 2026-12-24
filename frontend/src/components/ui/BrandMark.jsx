import { Sparkles } from 'lucide-react';

export function BrandMark({ collapsed = false }) {
  return (
    <div className="flex items-center gap-2.5 overflow-hidden">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand-600 text-white shadow-sm shadow-brand-600/20 dark:bg-brand-500">
        <Sparkles className="h-4 w-4" />
      </div>
      {!collapsed && (
        <div className="min-w-0 leading-tight">
          <div className="truncate text-sm font-semibold tracking-tight text-slate-900 dark:text-white">
            DocuMind RAG
          </div>
          <div className="truncate text-[11px] font-medium text-slate-500 dark:text-slate-400">
            Document Intelligence
          </div>
        </div>
      )}
    </div>
  );
}
