import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  FileText,
  HardDrive,
  Layers,
  Loader2,
  RefreshCw,
  Search,
} from 'lucide-react';
import {
  deleteDocument,
  fetchDocumentStats,
  formatBytes,
  getDocumentStatus,
  listDocuments,
  uploadDocuments,
} from '../api/documents.js';
import { DeleteConfirmModal } from '../components/documents/DeleteConfirmModal.jsx';
import { DocumentCard } from '../components/documents/DocumentCard.jsx';
import { DocumentDetailModal } from '../components/documents/DocumentDetailModal.jsx';
import { DocumentUploadZone } from '../components/documents/DocumentUploadZone.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { EmptyState } from '../components/ui/EmptyState.jsx';
import { Input } from '../components/ui/Input.jsx';
import { PageHeader } from '../components/ui/PageHeader.jsx';

const STATUS_FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'processing', label: 'Processing' },
  { id: 'processed', label: 'Processed' },
  { id: 'failed', label: 'Failed' },
];

export function DocumentsPage() {
  const [documents, setDocuments] = useState([]);
  const [stats, setStats] = useState(null);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [resultBanner, setResultBanner] = useState(null);

  const [detailDocId, setDetailDocId] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const loadData = useCallback(async ({ silent = false } = {}) => {
    if (!silent) {
      setIsLoading(true);
      setLoadError('');
    }
    try {
      const [docsData, statsData] = await Promise.all([
        listDocuments({ search, status: statusFilter }),
        fetchDocumentStats(),
      ]);
      setDocuments(docsData);
      setStats(statsData);
    } catch (err) {
      if (!silent) {
        setLoadError(err?.message || 'Unable to load your documents.');
      }
    } finally {
      if (!silent) setIsLoading(false);
    }
  }, [search, statusFilter]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadData();
    }, search ? 200 : 0);
    return () => clearTimeout(timer);
  }, [loadData, search]);

  // Poll /api/documents/{id}/status while any document is pending or processing
  useEffect(() => {
    const activeDocs = documents.filter(
      (doc) => doc.status === 'pending' || doc.status === 'processing'
    );
    if (activeDocs.length === 0) return undefined;

    const intervalId = setInterval(async () => {
      try {
        const updates = await Promise.all(
          activeDocs.map((doc) => getDocumentStatus(doc.id).catch(() => null))
        );
        let anyTerminalChange = false;
        setDocuments((prev) =>
          prev.map((doc) => {
            const match = updates.find((u) => u && u.id === doc.id);
            if (!match) return doc;
            if (match.status !== doc.status && (match.status === 'processed' || match.status === 'failed' || match.status === 'indexed')) {
              anyTerminalChange = true;
            }
            return {
              ...doc,
              status: match.status,
              page_count: match.page_count,
              chunk_count: match.chunk_count,
              error_message: match.error_message,
              updated_at: match.updated_at,
            };
          })
        );
        if (anyTerminalChange) {
          fetchDocumentStats().then(setStats).catch(() => {});
        }
      } catch {
        // Ignore transient polling errors
      }
    }, 1500);

    return () => clearInterval(intervalId);
  }, [documents]);

  const handleUpload = async (files, { chunkSize, chunkOverlap }) => {
    setIsUploading(true);
    setUploadProgress(0);
    setResultBanner(null);

    try {
      const res = await uploadDocuments(files, {
        chunkSize,
        chunkOverlap,
        onProgress: setUploadProgress,
      });

      const issues = [...(res.duplicates || []), ...(res.rejected || [])];
      setResultBanner({
        tone: issues.length > 0 ? 'warning' : 'success',
        message: res.message,
        issues,
      });

      await loadData({ silent: true });
      return true;
    } catch (err) {
      const payload = err?.raw?.response?.data;
      if (payload && (payload.duplicates || payload.rejected)) {
        const issues = [...(payload.duplicates || []), ...(payload.rejected || [])];
        setResultBanner({
          tone: payload.duplicates?.length && !payload.rejected?.length ? 'warning' : 'error',
          message: payload.message || 'Upload could not be completed.',
          issues,
        });
        return false;
      }

      setResultBanner({
        tone: 'error',
        message: err?.message || 'Upload failed. Please try again.',
        issues: [],
      });
      return false;
    } finally {
      setIsUploading(false);
      setUploadProgress(0);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    try {
      await deleteDocument(deleteTarget.id);
      if (detailDocId === deleteTarget.id) {
        setDetailDocId(null);
      }
      setDeleteTarget(null);
      await loadData({ silent: true });
    } catch (err) {
      setResultBanner({
        tone: 'error',
        message: err?.message || 'Failed to delete document.',
        issues: [],
      });
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Documents"
        description="Upload PDFs to extract normalized page text and generate overlapping, page-aware chunks."
        badge="PyMuPDF Engine"
        badgeTone="success"
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={() => loadData()}
            disabled={isLoading}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        }
      />

      {/* Aggregate stats row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card padding="p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Total Documents</span>
            <FileText className="h-4 w-4 text-slate-400" />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold text-slate-900 dark:text-white">
            {stats?.total_documents ?? 0}
          </p>
        </Card>

        <Card padding="p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Processed / Ready</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-500" />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold text-slate-900 dark:text-white">
            {(stats?.processed_documents ?? 0) + (stats?.indexed_documents ?? 0)}
          </p>
        </Card>

        <Card padding="p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Extracted Chunks</span>
            <Layers className="h-4 w-4 text-brand-500" />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold text-slate-900 dark:text-white">
            {stats?.total_chunks ?? 0}
          </p>
        </Card>

        <Card padding="p-4">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Pages / Storage</span>
            <HardDrive className="h-4 w-4 text-slate-400" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="font-mono text-2xl font-semibold text-slate-900 dark:text-white">
              {stats?.total_pages ?? 0}
            </span>
            <span className="text-xs text-slate-500 dark:text-slate-400">
              pages · {formatBytes(stats?.total_size_bytes ?? 0)}
            </span>
          </div>
        </Card>
      </div>

      {/* Drag & drop PDF upload zone */}
      <DocumentUploadZone
        onUpload={handleUpload}
        isUploading={isUploading}
        uploadProgress={uploadProgress}
        resultBanner={resultBanner}
        onDismissBanner={() => setResultBanner(null)}
      />

      {/* Search & Status Filters */}
      <Card padding="p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <Input
            id="document-search"
            icon={Search}
            placeholder="Search PDFs by filename..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full sm:max-w-sm"
          />

          <div className="flex flex-wrap items-center gap-1.5">
            {STATUS_FILTERS.map((filter) => {
              const active = statusFilter === filter.id;
              return (
                <button
                  key={filter.id}
                  type="button"
                  onClick={() => setStatusFilter(filter.id)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                    active
                      ? 'bg-brand-600 text-white dark:bg-brand-500'
                      : 'bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700'
                  }`}
                >
                  {filter.label}
                </button>
              );
            })}
          </div>
        </div>
      </Card>

      {/* Document Grid / Loading / Error / Empty */}
      {isLoading ? (
        <div className="flex flex-col items-center justify-center gap-2 py-12 text-xs text-slate-500">
          <Loader2 className="h-5 w-5 animate-spin text-brand-500" />
          Loading your documents...
        </div>
      ) : loadError ? (
        <div className="flex flex-col items-start justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50/80 p-4 sm:flex-row sm:items-center dark:border-rose-500/30 dark:bg-rose-500/10">
          <div className="flex items-center gap-2.5 text-xs text-rose-700 dark:text-rose-200">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{loadError}</span>
          </div>
          <Button variant="secondary" size="sm" onClick={() => loadData()}>
            Retry
          </Button>
        </div>
      ) : documents.length === 0 ? (
        <EmptyState
          icon={FileText}
          title={
            search || statusFilter !== 'all'
              ? 'No matching documents found'
              : 'No PDF documents uploaded yet'
          }
          description={
            search || statusFilter !== 'all'
              ? 'Try clearing your search query or switching the status filter.'
              : 'Drag and drop one or more PDF files above to extract text, normalize whitespace, and inspect page-aware chunks.'
          }
          action={
            (search || statusFilter !== 'all') && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setSearch('');
                  setStatusFilter('all');
                }}
              >
                Clear Filters
              </Button>
            )
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {documents.map((doc) => (
            <DocumentCard
              key={doc.id}
              document={doc}
              onView={(d) => setDetailDocId(d.id)}
              onDelete={(d) => setDeleteTarget(d)}
            />
          ))}
        </div>
      )}

      {/* Modals */}
      <DocumentDetailModal
        documentId={detailDocId}
        onClose={() => setDetailDocId(null)}
      />

      <DeleteConfirmModal
        document={deleteTarget}
        isDeleting={isDeleting}
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
