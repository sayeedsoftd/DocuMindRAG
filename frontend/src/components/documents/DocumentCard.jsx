import {
  AlertCircle,
  CheckCircle2,
  Eye,
  FileText,
  Layers,
  Loader2,
  Trash2,
} from 'lucide-react';
import { formatBytes } from '../../api/documents.js';
import { Badge } from '../ui/Badge.jsx';
import { Button } from '../ui/Button.jsx';
import { Card } from '../ui/Card.jsx';

const STATUS_META = {
  pending: { label: 'Pending', tone: 'neutral', icon: Loader2, spin: true },
  processing: { label: 'Processing', tone: 'brand', icon: Loader2, spin: true },
  processed: { label: 'Processed', tone: 'success', icon: CheckCircle2, spin: false },
  indexed: { label: 'Indexed', tone: 'success', icon: CheckCircle2, spin: false },
  failed: { label: 'Failed', tone: 'danger', icon: AlertCircle, spin: false },
};

export function DocumentCard({ document: doc, onView, onDelete }) {
  const meta = STATUS_META[doc.status] ?? STATUS_META.pending;
  const StatusIcon = meta.icon;

  const uploadedDate = new Date(doc.created_at).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });

  return (
    <Card className="flex flex-col justify-between gap-4 transition-colors hover:border-slate-300 dark:hover:border-slate-700">
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-brand-600 dark:border-slate-800 dark:bg-[#0D121D] dark:text-brand-400">
              <FileText className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h3
                className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100"
                title={doc.original_filename}
              >
                {doc.original_filename}
              </h3>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                {formatBytes(doc.file_size_bytes)} · {uploadedDate}
              </p>
            </div>
          </div>

          <Badge tone={meta.tone} className="shrink-0">
            <StatusIcon className={`h-3 w-3 ${meta.spin ? 'animate-spin' : ''}`} />
            {meta.label}
          </Badge>
        </div>

        {/* Metrics row */}
        <div className="grid grid-cols-2 gap-2 rounded-lg border border-slate-200/70 bg-slate-50/70 px-3 py-2 text-xs dark:border-slate-800/80 dark:bg-[#0D121D]">
          <div>
            <span className="text-[10px] font-medium tracking-wide text-slate-400 uppercase">
              Pages
            </span>
            <p className="font-mono text-sm font-semibold text-slate-900 dark:text-slate-100">
              {doc.page_count ?? '—'}
            </p>
          </div>
          <div>
            <span className="flex items-center gap-1 text-[10px] font-medium tracking-wide text-slate-400 uppercase">
              <Layers className="h-2.5 w-2.5" />
              Chunks
            </span>
            <p className="font-mono text-sm font-semibold text-slate-900 dark:text-slate-100">
              {doc.chunk_count}
            </p>
          </div>
        </div>

        {doc.status === 'failed' && doc.error_message && (
          <div className="rounded-lg border border-rose-200/80 bg-rose-50/70 px-3 py-2 text-[11px] leading-relaxed text-rose-700 dark:border-rose-500/25 dark:bg-rose-500/10 dark:text-rose-200">
            {doc.error_message}
          </div>
        )}
      </div>

      {/* Actions */}
      <div className="flex items-center justify-between gap-2 border-t border-slate-200/70 pt-3 dark:border-slate-800">
        <Button variant="secondary" size="sm" onClick={() => onView(doc)} className="flex-1">
          <Eye className="h-3.5 w-3.5" />
          Details &amp; Chunks
        </Button>
        <button
          type="button"
          onClick={() => onDelete(doc)}
          aria-label={`Delete ${doc.original_filename}`}
          title="Delete document"
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 text-slate-500 transition-colors hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 dark:border-slate-800 dark:text-slate-400 dark:hover:border-rose-500/30 dark:hover:bg-rose-500/10 dark:hover:text-rose-400"
        >
          <Trash2 className="h-3.5 w-3.5" />
        </button>
      </div>
    </Card>
  );
}
