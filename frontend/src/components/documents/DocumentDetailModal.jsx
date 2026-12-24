import { useEffect, useState } from 'react';
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  FileText,
  Layers,
  Loader2,
  X,
} from 'lucide-react';
import { formatBytes, getDocumentDetail } from '../../api/documents.js';
import { Badge } from '../ui/Badge.jsx';
import { Button } from '../ui/Button.jsx';

const PAGE_LIMIT = 15;

export function DocumentDetailModal({ documentId, onClose }) {
  const [detail, setDetail] = useState(null);
  const [offset, setOffset] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    setOffset(0);
  }, [documentId]);

  useEffect(() => {
    if (!documentId) return;
    let active = true;
    setIsLoading(true);
    setError('');

    getDocumentDetail(documentId, { chunkOffset: offset, chunkLimit: PAGE_LIMIT })
      .then((data) => {
        if (active) setDetail(data);
      })
      .catch((err) => {
        if (active) setError(err?.message || 'Unable to load document details.');
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [documentId, offset]);

  if (!documentId) return null;

  const totalChunks = detail?.total_chunks ?? 0;
  const hasPrev = offset > 0;
  const hasNext = offset + PAGE_LIMIT < totalChunks;

  const statusTone =
    detail?.status === 'processed' || detail?.status === 'indexed'
      ? 'success'
      : detail?.status === 'failed'
        ? 'danger'
        : 'brand';

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-[2px]"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl dark:border-slate-800 dark:bg-[#111622]"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-slate-200/80 px-6 py-4 dark:border-slate-800">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-400">
              <FileText className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h2 className="truncate text-base font-semibold text-slate-900 dark:text-white">
                {detail?.original_filename || 'Loading document...'}
              </h2>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                {detail && <Badge tone={statusTone}>{detail.status}</Badge>}
                {detail && <span>{formatBytes(detail.file_size_bytes)}</span>}
                {detail?.page_count != null && <span>{detail.page_count} page(s)</span>}
                {detail && <span>{detail.chunk_count} chunk(s)</span>}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5">
          {isLoading ? (
            <div className="flex flex-col items-center justify-center gap-2 py-12 text-xs text-slate-500">
              <Loader2 className="h-5 w-5 animate-spin text-brand-500" />
              Loading extracted metadata and chunks...
            </div>
          ) : error ? (
            <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50/80 p-4 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          ) : (
            <div className="space-y-5">
              {detail?.error_message && (
                <div className="rounded-lg border border-rose-200 bg-rose-50/80 p-3.5 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
                  <strong className="block font-semibold">Processing Error</strong>
                  <span className="mt-1 block">{detail.error_message}</span>
                </div>
              )}

              {/* Metadata grid */}
              <div className="grid gap-3 rounded-xl border border-slate-200/80 bg-slate-50/70 p-4 text-xs sm:grid-cols-3 dark:border-slate-800 dark:bg-[#0D121D]">
                <div>
                  <span className="text-[10px] font-semibold tracking-wider text-slate-400 uppercase">
                    SHA-256 Digest
                  </span>
                  <p className="mt-1 truncate font-mono text-[11px] text-slate-700 dark:text-slate-300">
                    {detail?.file_hash}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] font-semibold tracking-wider text-slate-400 uppercase">
                    Chunk Config
                  </span>
                  <p className="mt-1 font-mono text-[11px] text-slate-700 dark:text-slate-300">
                    {detail?.metadata?.chunk_size
                      ? `${detail.metadata.chunk_size} / overlap ${detail.metadata.chunk_overlap}`
                      : 'Default'}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] font-semibold tracking-wider text-slate-400 uppercase">
                    Estimated Tokens
                  </span>
                  <p className="mt-1 font-mono text-[11px] text-slate-700 dark:text-slate-300">
                    {detail?.metadata?.total_tokens_est ?? '—'}
                  </p>
                </div>
              </div>

              {/* Chunks */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <Layers className="h-4 w-4 text-brand-500" />
                    Extracted Chunks ({totalChunks})
                  </h3>
                  {totalChunks > 0 && (
                    <span className="font-mono text-[11px] text-slate-400">
                      Showing {offset + 1}–{Math.min(offset + PAGE_LIMIT, totalChunks)}
                    </span>
                  )}
                </div>

                {detail?.chunks?.length > 0 ? (
                  <div className="space-y-3">
                    {detail.chunks.map((chunk) => {
                      let parsedChunkMeta = null;
                      try {
                        parsedChunkMeta = chunk.metadata_json
                          ? JSON.parse(chunk.metadata_json)
                          : null;
                      } catch {
                        parsedChunkMeta = null;
                      }
                      const pageLabel =
                        parsedChunkMeta?.page_start &&
                        parsedChunkMeta.page_end &&
                        parsedChunkMeta.page_start !== parsedChunkMeta.page_end
                          ? `Pages ${parsedChunkMeta.page_start}–${parsedChunkMeta.page_end}`
                          : `Page ${chunk.page_number ?? '—'}`;

                      return (
                        <div
                          key={chunk.id}
                          className="rounded-xl border border-slate-200/80 bg-white p-4 dark:border-slate-800 dark:bg-[#0D121D]"
                        >
                          <div className="mb-2 flex flex-wrap items-center gap-2 text-[11px]">
                            <Badge tone="brand">Chunk #{chunk.chunk_index}</Badge>
                            <Badge tone="neutral">{pageLabel}</Badge>
                            <span className="font-mono text-slate-400">
                              {chunk.char_count} chars · ~{chunk.token_count ?? 0} words
                            </span>
                          </div>
                          <p className="whitespace-pre-wrap text-xs leading-relaxed text-slate-700 dark:text-slate-300">
                            {chunk.content}
                          </p>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-slate-200 py-8 text-center text-xs text-slate-400 dark:border-slate-800">
                    No chunks available for this document yet.
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Footer pagination */}
        {totalChunks > PAGE_LIMIT && (
          <div className="flex items-center justify-between border-t border-slate-200/80 px-6 py-3 dark:border-slate-800">
            <Button
              variant="secondary"
              size="sm"
              disabled={!hasPrev || isLoading}
              onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_LIMIT))}
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Previous
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={!hasNext || isLoading}
              onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
