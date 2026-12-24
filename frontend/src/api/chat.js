import { authApiClient } from './client.js';

/**
 * Send a question to the RAG-backed chat endpoint and persist both messages in SQLite.
 */
export async function askChat({
  question,
  conversationId = null,
  documentIds = null,
  topK = null,
  similarityThreshold = null,
  retrievalMode = null,
  enableReranking = null,
  enableQueryRewriting = null,
  enableContextualRetrieval = null,
}) {
  const payload = {
    question,
  };
  if (topK !== null && topK !== undefined) payload.top_k = topK;
  if (conversationId) payload.conversation_id = conversationId;
  if (Array.isArray(documentIds) && documentIds.length > 0) {
    payload.document_ids = documentIds;
  }
  if (similarityThreshold !== null && similarityThreshold !== undefined) {
    payload.similarity_threshold = similarityThreshold;
  }
  if (retrievalMode) payload.retrieval_mode = retrievalMode;
  if (enableReranking !== null) payload.enable_reranking = enableReranking;
  if (enableQueryRewriting !== null) payload.enable_query_rewriting = enableQueryRewriting;
  if (enableContextualRetrieval !== null) {
    payload.enable_contextual_retrieval = enableContextualRetrieval;
  }

  const response = await authApiClient.post('/chat/ask', payload, {
    timeout: 60000,
  });
  return response.data;
}

/**
 * List the authenticated user's persisted conversations.
 */
export async function listConversations({ search } = {}) {
  const params = {};
  if (search && search.trim()) params.search = search.trim();
  const response = await authApiClient.get('/chat/conversations', { params });
  return response.data;
}

/**
 * Create a new empty conversation.
 */
export async function createConversation({ title = 'New Conversation', documentIds = null } = {}) {
  const payload = { title };
  if (Array.isArray(documentIds) && documentIds.length > 0) {
    payload.document_ids = documentIds;
  }
  const response = await authApiClient.post('/chat/conversations', payload);
  return response.data;
}

/**
 * Fetch a single conversation along with its full ordered message & citation history.
 */
export async function getConversation(conversationId) {
  const response = await authApiClient.get(`/chat/conversations/${conversationId}`);
  return response.data;
}

/**
 * Rename or update a conversation.
 */
export async function updateConversation(conversationId, payload) {
  const response = await authApiClient.patch(`/chat/conversations/${conversationId}`, payload);
  return response.data;
}

/**
 * Permanently delete a conversation and all its messages.
 */
export async function deleteConversation(conversationId) {
  const response = await authApiClient.delete(`/chat/conversations/${conversationId}`);
  return response.data;
}
