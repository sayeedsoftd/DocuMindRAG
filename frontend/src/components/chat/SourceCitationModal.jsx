import { FileText, Hash, Layers, X } from 'lucide-react';
import { Badge } from '../ui/Badge.jsx';

export function SourceCitationModal({ source, onClose }) {
  if (!source) return null;

  const pageLabel =
    source.page_start != null && source.page_end != null && source.page_start !== source.page_end
      ? `Pages ${source.page_start}–${source.page_end}`
      : `Page ${source.page_number ?? '—'}`;

  const similarityPct = Math.max(0, Math.min(100, Math.round((source.similarity_score || 0) * 100)));

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-[2px]"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[84vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl dark:border-slate-800 dark:bg-[#111622]"
      >
        <div className="flex items-start justify-between gap-4 border-b border-slate-200/80 px-6 py-4 dark:border-slate-800">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-400">
              <FileText className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="brand">Source {source.source_number}</Badge>
                <h2 className="truncate text-sm font-semibold text-slate-900 dark:text-white">
                  {source.document_name}
                </h2>
              </div>
              <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{pageLabel}</p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close source citation"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5">
          {/* Similarity & reference metrics */}
          <div className="grid gap-3 rounded-xl border border-slate-200/80 bg-slate-50/70 p-4 text-xs sm:grid-cols-3 dark:border-slate-800 dark:bg-[#0D121D]">
            <div>
              <span className="text-[10px] font-semibold tracking-wider text-slate-400 uppercase">
                Cosine Similarity
              </span>
              <div className="mt-1.5 flex items-center gap-2">
                <span className="font-mono text-sm font-semibold text-slate-900 dark:text-white">
                  {source.similarity_score?.toFixed(3)}
                </span>
                <span className="text-[11px] text-slate-500">({similarityPct}%)</span>
              </div>
              <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
                <div
                  className="h-full rounded-full bg-brand-600 dark:bg-brand-500"
                  style={{ width: `${similarityPct}%` }}
                />
              </div>
            </div>

            <div>
              <span className="flex items-center gap-1 text-[10px] font-semibold tracking-wider text-slate-400 uppercase">
                <Layers className="h-3 w-3" />
                Chunk Ref
              </span>
              <p className="mt-1.5 font-mono text-xs text-slate-800 dark:text-slate-200">
                #{source.chunk_index ?? '—'}
              </p>
              <p className="mt-0.5 truncate font-mono text-[10px] text-slate-400">
                {source.chunk_id}
              </p>
            </div>

            <div>
              <span className="flex items-center gap-1 text-[10px] font-semibold tracking-wider text-slate-400 uppercase">
                <Hash className="h-3 w-3" />
                FAISS Vector ID
              </span>
              <p className="mt-1.5 font-mono text-xs text-slate-800 dark:text-slate-200">
                {source.vector_id}
              </p>
            </div>
          </div>

          {/* Full retrieved text */}
          <div>
            <h3 className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase dark:text-slate-400">
              Retrieved Passage
            </h3>
            <div className="whitespace-pre-wrap rounded-xl border border-slate-200/80 bg-white p-4 text-sm leading-relaxed text-slate-800 dark:border-slate-800 dark:bg-[#0D121D] dark:text-slate-200">
              {source.chunk_text || source.snippet}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
