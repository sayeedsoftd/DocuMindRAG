import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  FileText,
  Loader2,
  MessageSquare,
  Send,
  SlidersHorizontal,
  Sparkles,
  UploadCloud,
} from 'lucide-react';
import {
  askChat,
  deleteConversation,
  getConversation,
  listConversations,
  updateConversation,
} from '../api/chat.js';
import { listDocuments } from '../api/documents.js';
import { fetchUserSettings } from '../api/settings.js';
import { ConversationSidebar } from '../components/chat/ConversationSidebar.jsx';
import { MessageBubble } from '../components/chat/MessageBubble.jsx';
import { SourceCitationModal } from '../components/chat/SourceCitationModal.jsx';
import { Badge } from '../components/ui/Badge.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';

const STARTER_PROMPTS = [
  'Summarize the main topics covered in my uploaded documents.',
  'What key architectural decisions or requirements are described?',
  'List any important numbers, dates, or technical terms with citations.',
];

export function ChatPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const urlConvId = searchParams.get('c');

  const [conversations, setConversations] = useState([]);
  const [convSearch, setConvSearch] = useState('');
  const [activeConversationId, setActiveConversationId] = useState(urlConvId || null);
  const [messages, setMessages] = useState([]);
  const [indexedDocs, setIndexedDocs] = useState([]);

  const [selectedDocIds, setSelectedDocIds] = useState([]);
  const [retrievalMode, setRetrievalMode] = useState('hybrid');
  const [topK, setTopK] = useState(5);
  const [similarityThreshold, setSimilarityThreshold] = useState(0.25);
  const [enableReranking, setEnableReranking] = useState(false);
  const [enableQueryRewriting, setEnableQueryRewriting] = useState(false);
  const [enableContextualRetrieval, setEnableContextualRetrieval] = useState(false);
  const [showSettings, setShowSettings] = useState(false);

  const [input, setInput] = useState('');
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [chatError, setChatError] = useState('');
  const [lastFailedQuestion, setLastFailedQuestion] = useState('');

  const [inspectedSource, setInspectedSource] = useState(null);
  const [mobilePanelOpen, setMobilePanelOpen] = useState(false);

  const messagesEndRef = useRef(null);
  const textareaRef = useRef(null);

  const refreshConversations = useCallback(async (query = convSearch) => {
    try {
      const data = await listConversations({ search: query });
      setConversations(data);
    } catch {
      // Non-fatal sidebar fetch error
    }
  }, [convSearch]);

  useEffect(() => {
    refreshConversations(convSearch);
  }, [convSearch, refreshConversations]);

  useEffect(() => {
    listDocuments({ status: 'indexed' })
      .then(setIndexedDocs)
      .catch(() => setIndexedDocs([]));

    fetchUserSettings()
      .then((cfg) => {
        if (cfg.retrieval_mode) setRetrievalMode(cfg.retrieval_mode);
        if (typeof cfg.top_k === 'number') setTopK(cfg.top_k);
        if (typeof cfg.similarity_threshold === 'number') {
          setSimilarityThreshold(cfg.similarity_threshold);
        }
        setEnableReranking(Boolean(cfg.enable_reranking));
        setEnableQueryRewriting(Boolean(cfg.enable_query_rewriting));
        setEnableContextualRetrieval(Boolean(cfg.enable_contextual_retrieval));
      })
      .catch(() => {});
  }, []);

  // Load selected conversation messages whenever active ID changes
  const loadConversationMessages = useCallback(async (convId) => {
    if (!convId) {
      setMessages([]);
      return;
    }
    setIsLoadingHistory(true);
    setChatError('');
    try {
      const detail = await getConversation(convId);
      setMessages(detail.messages || []);
      if (detail.document_scope_json) {
        try {
          const parsed = JSON.parse(detail.document_scope_json);
          setSelectedDocIds(Array.isArray(parsed) ? parsed : []);
        } catch {
          setSelectedDocIds([]);
        }
      } else {
        setSelectedDocIds([]);
      }
    } catch (err) {
      setChatError(err?.message || 'Unable to load conversation messages.');
      setMessages([]);
    } finally {
      setIsLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    if (urlConvId && urlConvId !== activeConversationId) {
      setActiveConversationId(urlConvId);
      loadConversationMessages(urlConvId);
    } else if (urlConvId && messages.length === 0) {
      loadConversationMessages(urlConvId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlConvId]);

  // Smooth auto-scroll on new messages or loading state
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isSending]);

  const handleSelectConversation = (convId) => {
    setActiveConversationId(convId);
    setSearchParams({ c: convId }, { replace: true });
    setChatError('');
    loadConversationMessages(convId);
  };

  const handleNewChat = () => {
    setActiveConversationId(null);
    setMessages([]);
    setSelectedDocIds([]);
    setChatError('');
    setLastFailedQuestion('');
    setSearchParams({}, { replace: true });
    textareaRef.current?.focus();
  };

  const handleRenameConversation = async (convId, newTitle) => {
    try {
      await updateConversation(convId, { title: newTitle });
      refreshConversations();
    } catch (err) {
      setChatError(err?.message || 'Could not rename conversation.');
    }
  };

  const handleDeleteConversation = async (conv) => {
    if (!window.confirm(`Delete conversation "${conv.title}"? This removes all its messages.`)) {
      return;
    }
    try {
      await deleteConversation(conv.id);
      if (activeConversationId === conv.id) {
        handleNewChat();
      }
      refreshConversations();
    } catch (err) {
      setChatError(err?.message || 'Could not delete conversation.');
    }
  };

  const toggleDocScope = (docId) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const sendQuestion = async (rawQuestion, { reuseConversation = true } = {}) => {
    const question = (rawQuestion || '').trim();
    if (!question) {
      setChatError('Please enter a question before sending.');
      return;
    }
    if (isSending) return;

    setChatError('');
    setLastFailedQuestion('');
    setIsSending(true);
    setInput('');

    // Optimistic user bubble so the interface feels instantaneous
    const tempId = `temp-${Date.now()}`;
    const optimisticMsg = {
      id: tempId,
      role: 'user',
      content: question,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticMsg]);

    try {
      const response = await askChat({
        question,
        conversationId: reuseConversation ? activeConversationId : null,
        documentIds: selectedDocIds.length > 0 ? selectedDocIds : null,
        topK: Number(topK) || 5,
        similarityThreshold: Number(similarityThreshold),
        retrievalMode,
        enableReranking,
        enableQueryRewriting,
        enableContextualRetrieval,
      });

      const convId = response.conversation.id;
      if (activeConversationId !== convId) {
        setActiveConversationId(convId);
        setSearchParams({ c: convId }, { replace: true });
      }

      setMessages((prev) => [
        ...prev.filter((m) => m.id !== tempId),
        response.user_message,
        response.assistant_message,
      ]);
      refreshConversations();
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      setLastFailedQuestion(question);
      setInput(question);
      setChatError(err?.message || 'Failed to get a response from the RAG assistant.');
    } finally {
      setIsSending(false);
    }
  };

  const handleRetryForMessage = (assistantIndex) => {
    // Find the preceding user message and re-ask it
    for (let i = assistantIndex - 1; i >= 0; i -= 1) {
      if (messages[i]?.role === 'user') {
        sendQuestion(messages[i].content);
        break;
      }
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendQuestion(input);
    }
  };

  const activeConv = conversations.find((c) => c.id === activeConversationId);

  return (
    <div className="flex h-[calc(100vh-8.5rem)] min-h-[540px] flex-col overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-xs dark:border-slate-800/90 dark:bg-[#0D111A]">
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* Conversation Sidebar */}
        <ConversationSidebar
          conversations={conversations}
          activeId={activeConversationId}
          search={convSearch}
          onSearchChange={setConvSearch}
          onSelect={handleSelectConversation}
          onNewChat={handleNewChat}
          onRename={handleRenameConversation}
          onDelete={handleDeleteConversation}
          mobileOpen={mobilePanelOpen}
          onCloseMobile={() => setMobilePanelOpen(false)}
        />

        {/* Main Chat Workspace */}
        <div className="flex min-w-0 flex-1 flex-col bg-slate-50/50 dark:bg-[#090C12]">
          {/* Chat Header */}
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 bg-white px-4 py-3 sm:px-5 dark:border-slate-800/90 dark:bg-[#0D111A]">
            <div className="flex min-w-0 items-center gap-2.5">
              <button
                type="button"
                onClick={() => setMobilePanelOpen(true)}
                aria-label="Open conversation list"
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 text-slate-600 lg:hidden dark:border-slate-800 dark:text-slate-300"
              >
                <MessageSquare className="h-4 w-4" />
              </button>
              <Sparkles className="hidden h-4 w-4 shrink-0 text-brand-500 sm:block" />
              <div className="min-w-0">
                <h1 className="truncate text-sm font-semibold text-slate-900 dark:text-white">
                  {activeConv?.title || 'New AI Document Chat'}
                </h1>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  {selectedDocIds.length > 0
                    ? `Scoped to ${selectedDocIds.length} selected PDF(s)`
                    : `${indexedDocs.length} indexed PDF(s) searchable`}
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <Badge tone="brand" className="hidden sm:inline-flex">
                {retrievalMode} · Top-{topK} · ≥{similarityThreshold}
              </Badge>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setShowSettings((prev) => !prev)}
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Context &amp; Params</span>
              </Button>
            </div>
          </div>

          {/* Retrieval Params & Document Scope Drawer */}
          {showSettings && (
            <div className="shrink-0 border-b border-slate-200/80 bg-white px-4 py-3.5 sm:px-5 dark:border-slate-800/90 dark:bg-[#111622]">
              <div className="grid gap-4 md:grid-cols-12">
                <div className="space-y-2 md:col-span-4">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-200">
                      Retrieval Mode
                    </label>
                    <select
                      value={retrievalMode}
                      onChange={(e) => setRetrievalMode(e.target.value)}
                      className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 dark:border-slate-700 dark:bg-[#0D121D] dark:text-slate-100"
                    >
                      <option value="hybrid">Hybrid (FAISS + BM25 + RRF)</option>
                      <option value="semantic">Semantic (FAISS only)</option>
                      <option value="bm25">Keyword (BM25 only)</option>
                    </select>
                  </div>

                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-700 dark:text-slate-200">
                      Top-K Chunks
                    </span>
                    <span className="font-mono text-brand-600 dark:text-brand-400">{topK}</span>
                  </div>
                  <input
                    type="range"
                    min={1}
                    max={15}
                    value={topK}
                    onChange={(e) => setTopK(Number(e.target.value))}
                    className="w-full accent-brand-600"
                  />

                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-700 dark:text-slate-200">
                      Similarity Threshold
                    </span>
                    <span className="font-mono text-brand-600 dark:text-brand-400">
                      {similarityThreshold.toFixed(2)}
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={0.9}
                    step={0.05}
                    value={similarityThreshold}
                    onChange={(e) => setSimilarityThreshold(Number(e.target.value))}
                    className="w-full accent-brand-600"
                  />

                  <div className="flex flex-wrap gap-3 pt-1 text-[11px] text-slate-600 dark:text-slate-300">
                    <label className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={enableReranking}
                        onChange={(e) => setEnableReranking(e.target.checked)}
                        className="accent-brand-600"
                      />
                      Rerank
                    </label>
                    <label className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={enableQueryRewriting}
                        onChange={(e) => setEnableQueryRewriting(e.target.checked)}
                        className="accent-brand-600"
                      />
                      Rewrite
                    </label>
                    <label className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={enableContextualRetrieval}
                        onChange={(e) => setEnableContextualRetrieval(e.target.checked)}
                        className="accent-brand-600"
                      />
                      Contextual
                    </label>
                  </div>
                </div>

                <div className="md:col-span-8">
                  <div className="mb-2 flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-700 dark:text-slate-200">
                      Filter to Specific Indexed PDFs (optional)
                    </span>
                    {selectedDocIds.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setSelectedDocIds([])}
                        className="text-[11px] font-medium text-brand-600 hover:underline dark:text-brand-400"
                      >
                        Clear filter (search all)
                      </button>
                    )}
                  </div>
                  {indexedDocs.length === 0 ? (
                    <p className="text-xs text-slate-400">
                      No indexed PDFs available yet. Upload PDFs in Documents first.
                    </p>
                  ) : (
                    <div className="flex max-h-24 flex-wrap gap-1.5 overflow-y-auto">
                      {indexedDocs.map((doc) => {
                        const checked = selectedDocIds.includes(doc.id);
                        return (
                          <button
                            key={doc.id}
                            type="button"
                            onClick={() => toggleDocScope(doc.id)}
                            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                              checked
                                ? 'border-brand-500 bg-brand-50 text-brand-700 dark:border-brand-400 dark:bg-brand-500/20 dark:text-brand-200'
                                : 'border-slate-200 bg-slate-50 text-slate-600 hover:border-slate-300 dark:border-slate-700 dark:bg-[#0D121D] dark:text-slate-300'
                            }`}
                          >
                            <FileText className="h-3 w-3 shrink-0" />
                            <span className="max-w-[180px] truncate">{doc.original_filename}</span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Message Stream */}
          <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6">
            {isLoadingHistory ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 text-xs text-slate-500">
                <Loader2 className="h-5 w-5 animate-spin text-brand-500" />
                Loading conversation history...
              </div>
            ) : messages.length === 0 ? (
              <div className="mx-auto flex h-full max-w-2xl flex-col items-center justify-center text-center">
                <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-50 text-brand-600 ring-1 ring-brand-200/80 dark:bg-brand-500/15 dark:text-brand-400 dark:ring-brand-500/30">
                  <Sparkles className="h-6 w-6" />
                </div>
                <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
                  Ask anything about your PDFs
                </h2>
                <p className="mt-1.5 max-w-md text-sm text-slate-500 dark:text-slate-400">
                  Questions are embedded locally, matched via FAISS cosine similarity, and answered
                  by Gemini with verifiable page citations.
                </p>

                {indexedDocs.length === 0 ? (
                  <Link to="/documents" className="mt-6">
                    <Button variant="primary" size="md">
                      <UploadCloud className="h-4 w-4" />
                      Upload &amp; Index Your First PDF
                    </Button>
                  </Link>
                ) : (
                  <div className="mt-6 grid w-full gap-2.5 sm:grid-cols-3">
                    {STARTER_PROMPTS.map((prompt) => (
                      <Card
                        key={prompt}
                        padding="p-3.5"
                        onClick={() => sendQuestion(prompt)}
                        role="button"
                        tabIndex={0}
                        onKeyDown={(e) => e.key === 'Enter' && sendQuestion(prompt)}
                        className="cursor-pointer text-left text-xs leading-relaxed text-slate-700 transition-colors hover:border-brand-300 hover:bg-brand-50/40 dark:text-slate-300 dark:hover:border-brand-500/40 dark:hover:bg-brand-500/5"
                      >
                        {prompt}
                      </Card>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <div className="mx-auto max-w-4xl space-y-5">
                {messages.map((msg, idx) => (
                  <MessageBubble
                    key={msg.id}
                    message={msg}
                    onInspectSource={setInspectedSource}
                    isRetrying={isSending}
                    onRetry={
                      msg.role === 'assistant' ? () => handleRetryForMessage(idx) : undefined
                    }
                  />
                ))}

                {isSending && (
                  <div className="flex items-start gap-3">
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-50 text-brand-600 ring-1 ring-brand-200/70 dark:bg-brand-500/15 dark:text-brand-400 dark:ring-brand-500/30">
                      <Loader2 className="h-4 w-4 animate-spin" />
                    </div>
                    <div className="rounded-2xl rounded-tl-sm border border-slate-200/80 bg-white px-4 py-3 text-xs text-slate-500 dark:border-slate-800 dark:bg-[#111622] dark:text-slate-400">
                      Searching FAISS vectors and generating grounded answer...
                    </div>
                  </div>
                )}

                <div ref={messagesEndRef} />
              </div>
            )}
          </div>

          {/* Error Banner */}
          {chatError && (
            <div className="mx-4 mb-2 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50/90 px-3.5 py-2.5 text-xs text-rose-700 sm:mx-6 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
              <div className="flex items-center gap-2">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{chatError}</span>
              </div>
              {lastFailedQuestion && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => sendQuestion(lastFailedQuestion)}
                >
                  Retry
                </Button>
              )}
            </div>
          )}

          {/* Composer */}
          <div className="shrink-0 border-t border-slate-200/80 bg-white p-3.5 sm:px-5 dark:border-slate-800/90 dark:bg-[#0D111A]">
            <div className="mx-auto max-w-4xl">
              <div className="flex items-end gap-2 rounded-xl border border-slate-200 bg-slate-50/80 p-2 transition-colors focus-within:border-brand-500 focus-within:bg-white focus-within:ring-2 focus-within:ring-brand-500/15 dark:border-slate-700/80 dark:bg-[#111622] dark:focus-within:border-brand-400">
                <textarea
                  ref={textareaRef}
                  rows={1}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  disabled={isSending}
                  placeholder="Ask a question about your PDF documents... (Enter to send, Shift+Enter for newline)"
                  className="max-h-36 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none disabled:opacity-60 dark:text-slate-100 dark:placeholder:text-slate-500"
                />
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => sendQuestion(input)}
                  disabled={isSending || !input.trim()}
                  className="h-9 px-3.5"
                >
                  {isSending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Send className="h-3.5 w-3.5" />
                  )}
                  <span className="hidden sm:inline">Send</span>
                </Button>
              </div>
              <p className="mt-1.5 text-center text-[10px] text-slate-400 dark:text-slate-500">
                Answers are grounded in your retrieved FAISS document chunks. Always verify citations.
              </p>
            </div>
          </div>
        </div>
      </div>

      <SourceCitationModal
        source={inspectedSource}
        onClose={() => setInspectedSource(null)}
      />
    </div>
  );
}
