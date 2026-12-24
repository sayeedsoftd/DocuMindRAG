import { useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  FileText,
  RotateCcw,
  Sparkles,
  User,
} from 'lucide-react';
import { Badge } from '../ui/Badge.jsx';
import { MarkdownContent } from './MarkdownContent.jsx';

export function MessageBubble({ message, onInspectSource, onRetry, isRetrying }) {
  const [copied, setCopied] = useState(false);
  const isUser = message.role === 'user';
  const sources = Array.isArray(message.sources) ? message.sources : [];
  const hasLowContext = !isUser && sources.length === 0 && message.content?.toLowerCase().includes('could not find sufficient');

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content || '');
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard unavailable
    }
  };

  if (isUser) {
    return (
      <div className="flex justify-end gap-3">
        <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-brand-600 px-4 py-3 text-sm leading-relaxed text-white shadow-sm sm:max-w-[75%] dark:bg-brand-500">
          <p className="whitespace-pre-wrap">{message.content}</p>
        </div>
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-slate-200 bg-white text-slate-600 dark:border-slate-700 dark:bg-[#161C2B] dark:text-slate-300">
          <User className="h-4 w-4" />
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start gap-3">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-50 text-brand-600 ring-1 ring-brand-200/70 dark:bg-brand-500/15 dark:text-brand-400 dark:ring-brand-500/30">
        <Sparkles className="h-4 w-4" />
      </div>

      <div className="min-w-0 max-w-[90%] flex-1 space-y-2.5 sm:max-w-[82%]">
        <div className="rounded-2xl rounded-tl-sm border border-slate-200/80 bg-white px-4 py-3.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)] dark:border-slate-800 dark:bg-[#111622] dark:shadow-none">
          {hasLowContext && (
            <div className="mb-2.5 inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-700 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
              <AlertTriangle className="h-3 w-3" />
              Insufficient document context
            </div>
          )}

          <MarkdownContent content={message.content} />

          {/* Source citation chips */}
          {sources.length > 0 && (
            <div className="mt-4 border-t border-slate-200/70 pt-3 dark:border-slate-800">
              <div className="mb-2 text-[10px] font-semibold tracking-wider text-slate-400 uppercase dark:text-slate-500">
                Sources Cited ({sources.length})
              </div>
              <div className="flex flex-wrap gap-2">
                {sources.map((src) => {
                  const pct = Math.round((src.similarity_score || 0) * 100);
                  return (
                    <button
                      key={`${src.chunk_id}-${src.source_number}`}
                      type="button"
                      onClick={() => onInspectSource(src)}
                      title={src.snippet}
                      className="group inline-flex max-w-full items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50/80 px-2.5 py-1.5 text-left text-[11px] transition-colors hover:border-brand-300 hover:bg-brand-50/70 dark:border-slate-700/80 dark:bg-[#0D121D] dark:hover:border-brand-500/40 dark:hover:bg-brand-500/10"
                    >
                      <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded bg-brand-600 font-mono text-[9px] font-semibold text-white dark:bg-brand-500">
                        {src.source_number}
                      </span>
                      <FileText className="h-3 w-3 shrink-0 text-slate-400 group-hover:text-brand-500" />
                      <span className="max-w-[160px] truncate font-medium text-slate-700 dark:text-slate-200">
                        {src.document_name}
                      </span>
                      <span className="shrink-0 text-slate-400">
                        p.{src.page_number ?? '—'}
                      </span>
                      <Badge tone="neutral" className="px-1.5 py-0 font-mono text-[10px]">
                        {pct}%
                      </Badge>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Message action bar */}
        <div className="flex flex-wrap items-center gap-2 px-1 text-[11px] text-slate-400 dark:text-slate-500">
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 transition-colors hover:bg-slate-200/60 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-500" />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                Copy
              </>
            )}
          </button>

          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              disabled={isRetrying}
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 transition-colors hover:bg-slate-200/60 hover:text-slate-700 disabled:opacity-50 dark:hover:bg-slate-800 dark:hover:text-slate-200"
            >
              <RotateCcw className={`h-3 w-3 ${isRetrying ? 'animate-spin' : ''}`} />
              Retry
            </button>
          )}

          {typeof message.latency_ms === 'number' && message.latency_ms > 0 && (
            <span className="font-mono text-[10px]">
              {(message.latency_ms / 1000).toFixed(2)}s
            </span>
          )}
          {message.token_usage?.total_tokens > 0 && (
            <span className="font-mono text-[10px]">
              {message.token_usage.total_tokens} tok
            </span>
          )}
          {message.model_name && (
            <span className="hidden font-mono text-[10px] sm:inline">{message.model_name}</span>
          )}
        </div>
      </div>
    </div>
  );
}
