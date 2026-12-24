import { authApiClient } from './client.js';

export function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const idx = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  const value = bytes / 1024 ** idx;
  return `${value >= 10 || idx === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[idx]}`;
}

/**
 * Upload one or more PDF files with live upload progress via Axios.
 */
export async function uploadDocuments(files, { chunkSize, chunkOverlap, onProgress } = {}) {
  const formData = new FormData();
  for (const file of files) {
    formData.append('files', file);
  }
  if (chunkSize) formData.append('chunk_size', String(chunkSize));
  if (chunkOverlap !== undefined && chunkOverlap !== '') {
    formData.append('chunk_overlap', String(chunkOverlap));
  }

  const response = await authApiClient.post('/documents/upload', formData, {
    timeout: 120000,
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (event) => {
      if (onProgress && event.total) {
        const percent = Math.min(100, Math.round((event.loaded * 100) / event.total));
        onProgress(percent);
      }
    },
  });
  return response.data;
}

/**
 * List authenticated user's documents with optional search & status filters.
 */
export async function listDocuments({ search, status } = {}) {
  const params = {};
  if (search && search.trim()) params.search = search.trim();
  if (status && status !== 'all') params.status = status;
  const response = await authApiClient.get('/documents', { params });
  return response.data;
}

/**
 * Fetch aggregate document statistics for the authenticated user.
 */
export async function fetchDocumentStats() {
  const response = await authApiClient.get('/documents/stats');
  return response.data;
}

/**
 * Fetch document metadata and paginated extracted chunks.
 */
export async function getDocumentDetail(documentId, { chunkOffset = 0, chunkLimit = 25 } = {}) {
  const response = await authApiClient.get(`/documents/${documentId}`, {
    params: {
      include_chunks: true,
      chunk_offset: chunkOffset,
      chunk_limit: chunkLimit,
    },
  });
  return response.data;
}

/**
 * Lightweight processing status polling endpoint.
 */
export async function getDocumentStatus(documentId) {
  const response = await authApiClient.get(`/documents/${documentId}/status`);
  return response.data;
}

/**
 * Permanently delete a document, its stored PDF file, and all extracted chunks.
 */
export async function deleteDocument(documentId) {
  const response = await authApiClient.delete(`/documents/${documentId}`);
  return response.data;
}
