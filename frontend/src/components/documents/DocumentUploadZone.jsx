import { useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  FileWarning,
  Loader2,
  SlidersHorizontal,
  UploadCloud,
  X,
} from 'lucide-react';
import { formatBytes } from '../../api/documents.js';
import { Button } from '../ui/Button.jsx';
import { Card } from '../ui/Card.jsx';

const MAX_FILE_BYTES = 25 * 1024 * 1024;
const MAX_FILES = 10;

export function DocumentUploadZone({ onUpload, isUploading, uploadProgress, resultBanner, onDismissBanner }) {
  const inputRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [localError, setLocalError] = useState('');
  const [showChunkOptions, setShowChunkOptions] = useState(false);
  const [chunkSize, setChunkSize] = useState(512);
  const [chunkOverlap, setChunkOverlap] = useState(64);

  const stageFiles = (fileList) => {
    setLocalError('');
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;

    const valid = [];
    const errors = [];

    for (const file of incoming) {
      if (!file.name.toLowerCase().endsWith('.pdf')) {
        errors.push(`${file.name}: Only .pdf files are supported.`);
        continue;
      }
      if (file.size === 0) {
        errors.push(`${file.name}: File is empty.`);
        continue;
      }
      if (file.size > MAX_FILE_BYTES) {
        errors.push(`${file.name}: Exceeds 25 MB limit.`);
        continue;
      }
      valid.push(file);
    }

    setSelectedFiles((prev) => {
      const merged = [...prev];
      for (const f of valid) {
        if (!merged.some((existing) => existing.name === f.name && existing.size === f.size)) {
          merged.push(f);
        }
      }
      if (merged.length > MAX_FILES) {
        errors.push(`Maximum ${MAX_FILES} PDF files per upload batch.`);
        return merged.slice(0, MAX_FILES);
      }
      return merged;
    });

    if (errors.length) {
      setLocalError(errors[0]);
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    if (isUploading) return;
    stageFiles(e.dataTransfer.files);
  };

  const removeFile = (index) => {
    setSelectedFiles((prev) => prev.filter((_, idx) => idx !== index));
  };

  const handleStartUpload = async () => {
    setLocalError('');
    const parsedSize = Number(chunkSize);
    const parsedOverlap = Number(chunkOverlap);

    if (!Number.isInteger(parsedSize) || parsedSize < 100 || parsedSize > 4000) {
      setLocalError('Chunk size must be an integer between 100 and 4000 characters.');
      return;
    }
    if (!Number.isInteger(parsedOverlap) || parsedOverlap < 0 || parsedOverlap >= parsedSize) {
      setLocalError('Chunk overlap must be between 0 and chunk size - 1.');
      return;
    }

    const ok = await onUpload(selectedFiles, {
      chunkSize: parsedSize,
      chunkOverlap: parsedOverlap,
    });
    if (ok) {
      setSelectedFiles([]);
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  return (
    <Card padding="p-5" className="space-y-4">
      {/* Dropzone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!isUploading) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        onClick={() => !isUploading && inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if ((e.key === 'Enter' || e.key === ' ') && !isUploading) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition-all ${
          isDragging
            ? 'border-brand-500 bg-brand-50/70 dark:border-brand-400 dark:bg-brand-500/10'
            : 'border-slate-300/90 bg-slate-50/60 hover:border-brand-400 hover:bg-slate-50 dark:border-slate-700 dark:bg-[#0D121D] dark:hover:border-brand-500/60'
        } ${isUploading ? 'pointer-events-none opacity-75' : ''}`}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          multiple
          className="hidden"
          onChange={(e) => stageFiles(e.target.files)}
        />
        <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-xl border border-slate-200 bg-white text-brand-600 shadow-xs dark:border-slate-800 dark:bg-[#151B2B] dark:text-brand-400">
          <UploadCloud className="h-5 w-5" />
        </div>
        <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
          Drop PDF files here, or <span className="text-brand-600 dark:text-brand-400">browse</span>
        </p>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          Supports multiple PDFs · Up to 25 MB per file · Up to 10 files per batch
        </p>
      </div>

      {/* Chunking options toggle */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setShowChunkOptions((prev) => !prev)}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 transition-colors hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
        >
          <SlidersHorizontal className="h-3.5 w-3.5" />
          Chunking parameters ({chunkSize} chars · {chunkOverlap} overlap)
        </button>

        {selectedFiles.length > 0 && !isUploading && (
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={() => setSelectedFiles([])}>
              Clear ({selectedFiles.length})
            </Button>
            <Button variant="primary" size="sm" onClick={handleStartUpload}>
              <UploadCloud className="h-3.5 w-3.5" />
              Upload {selectedFiles.length} PDF{selectedFiles.length > 1 ? 's' : ''}
            </Button>
          </div>
        )}
      </div>

      {showChunkOptions && (
        <div className="grid gap-3 rounded-lg border border-slate-200/80 bg-slate-50/70 p-3 sm:grid-cols-2 dark:border-slate-800 dark:bg-[#0D121D]">
          <div>
            <label
              htmlFor="chunk-size"
              className="mb-1 block text-[11px] font-medium text-slate-600 dark:text-slate-400"
            >
              Chunk Size (characters, 100–4000)
            </label>
            <input
              id="chunk-size"
              type="number"
              min={100}
              max={4000}
              value={chunkSize}
              onChange={(e) => setChunkSize(e.target.value)}
              disabled={isUploading}
              className="w-full rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-900 focus:border-brand-500 focus:outline-none dark:border-slate-700 dark:bg-[#111622] dark:text-slate-100"
            />
          </div>
          <div>
            <label
              htmlFor="chunk-overlap"
              className="mb-1 block text-[11px] font-medium text-slate-600 dark:text-slate-400"
            >
              Chunk Overlap (characters)
            </label>
            <input
              id="chunk-overlap"
              type="number"
              min={0}
              max={Math.max(0, Number(chunkSize) - 1)}
              value={chunkOverlap}
              onChange={(e) => setChunkOverlap(e.target.value)}
              disabled={isUploading}
              className="w-full rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-900 focus:border-brand-500 focus:outline-none dark:border-slate-700 dark:bg-[#111622] dark:text-slate-100"
            />
          </div>
        </div>
      )}

      {/* Selected file queue */}
      {selectedFiles.length > 0 && (
        <ul className="space-y-1.5">
          {selectedFiles.map((file, idx) => (
            <li
              key={`${file.name}-${file.size}`}
              className="flex items-center justify-between gap-3 rounded-lg border border-slate-200/80 bg-white px-3 py-2 text-xs dark:border-slate-800 dark:bg-[#0D121D]"
            >
              <span className="min-w-0 truncate font-medium text-slate-800 dark:text-slate-200">
                {file.name}
              </span>
              <div className="flex shrink-0 items-center gap-2">
                <span className="font-mono text-[11px] text-slate-400">
                  {formatBytes(file.size)}
                </span>
                {!isUploading && (
                  <button
                    type="button"
                    onClick={() => removeFile(idx)}
                    aria-label={`Remove ${file.name}`}
                    className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      {/* Upload progress bar */}
      {isUploading && (
        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-xs text-slate-600 dark:text-slate-300">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-brand-500" />
              Uploading PDFs to backend...
            </span>
            <span className="font-mono text-[11px]">{uploadProgress}%</span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
            <div
              className="h-full rounded-full bg-brand-600 transition-all duration-150 dark:bg-brand-500"
              style={{ width: `${uploadProgress}%` }}
            />
          </div>
        </div>
      )}

      {/* Local validation error */}
      {localError && (
        <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50/80 p-3 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{localError}</span>
        </div>
      )}

      {/* Server batch upload feedback */}
      {resultBanner && (
        <div
          className={`rounded-lg border p-3 text-xs ${
            resultBanner.tone === 'success'
              ? 'border-emerald-200 bg-emerald-50/80 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200'
              : resultBanner.tone === 'warning'
                ? 'border-amber-200 bg-amber-50/80 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200'
                : 'border-rose-200 bg-rose-50/80 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200'
          }`}
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-start gap-2">
              {resultBanner.tone === 'success' ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
              ) : resultBanner.tone === 'warning' ? (
                <FileWarning className="mt-0.5 h-4 w-4 shrink-0" />
              ) : (
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              )}
              <div className="space-y-1">
                <p className="font-medium">{resultBanner.message}</p>
                {resultBanner.issues?.length > 0 && (
                  <ul className="list-disc pl-4 text-[11px] opacity-90">
                    {resultBanner.issues.map((issue, i) => (
                      <li key={i}>
                        <strong>{issue.filename}:</strong> {issue.reason}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={onDismissBanner}
              aria-label="Dismiss message"
              className="rounded p-0.5 opacity-70 hover:opacity-100"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}
