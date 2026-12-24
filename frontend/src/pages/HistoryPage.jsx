import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  Check,
  History,
  Loader2,
  MessageSquare,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import {
  deleteConversation,
  listConversations,
  updateConversation,
} from '../api/chat.js';
import { Badge } from '../components/ui/Badge.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { EmptyState } from '../components/ui/EmptyState.jsx';
import { Input } from '../components/ui/Input.jsx';
import { PageHeader } from '../components/ui/PageHeader.jsx';

export function HistoryPage() {
  const [conversations, setConversations] = useState([]);
  const [search, setSearch] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [editingId, setEditingId] = useState(null);
  const [draftTitle, setDraftTitle] = useState('');

  const loadConversations = useCallback(async () => {
    setIsLoading(true);
    setError('');
    try {
      const data = await listConversations({ search });
      setConversations(data);
    } catch (err) {
      setError(err?.message || 'Unable to load chat history.');
    } finally {
      setIsLoading(false);
    }
  }, [search]);

  useEffect(() => {
    const timer = setTimeout(loadConversations, search ? 200 : 0);
    return () => clearTimeout(timer);
  }, [loadConversations, search]);

  const handleRename = async (id) => {
    const trimmed = draftTitle.trim();
    setEditingId(null);
    if (!trimmed) return;
    try {
      await updateConversation(id, { title: trimmed });
      loadConversations();
    } catch (err) {
      setError(err?.message || 'Failed to rename conversation.');
    }
  };

  const handleDelete = async (conv) => {
    if (!window.confirm(`Permanently delete "${conv.title}" and all messages?`)) return;
    try {
      await deleteConversation(conv.id);
      setConversations((prev) => prev.filter((item) => item.id !== conv.id));
    } catch (err) {
      setError(err?.message || 'Failed to delete conversation.');
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Chat History"
        description="Browse, search, rename, resume, or delete your persisted RAG conversations."
        badge={`${conversations.length} saved`}
        badgeTone="brand"
        actions={
          <Link to="/chat">
            <Button variant="primary" size="sm">
              <Plus className="h-4 w-4" />
              New Chat
            </Button>
          </Link>
        }
      />

      <Card padding="p-4">
        <Input
          id="history-search"
          icon={Search}
          placeholder="Search conversations by title..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full sm:max-w-sm"
        />
      </Card>

      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50/80 p-3.5 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {isLoading ? (
        <div className="flex flex-col items-center justify-center gap-2 py-12 text-xs text-slate-500">
          <Loader2 className="h-5 w-5 animate-spin text-brand-500" />
          Loading conversation history...
        </div>
      ) : conversations.length === 0 ? (
        <EmptyState
          icon={History}
          title={search ? 'No matching conversations' : 'No saved conversations yet'}
          description={
            search
              ? 'Try clearing your search query.'
              : 'Start a conversation in AI Chat to ask questions about your uploaded PDFs and persist grounded answers with citations.'
          }
          action={
            <Link to="/chat">
              <Button variant="primary" size="sm">
                Open AI Chat
              </Button>
            </Link>
          }
        />
      ) : (
        <div className="space-y-3">
          {conversations.map((conv) => {
            const isEditing = editingId === conv.id;
            const updatedLabel = new Date(conv.updated_at).toLocaleString(undefined, {
              month: 'short',
              day: 'numeric',
              hour: '2-digit',
              minute: '2-digit',
            });

            return (
              <Card
                key={conv.id}
                padding="p-4"
                className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex min-w-0 flex-1 items-start gap-3">
                  <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-400">
                    <MessageSquare className="h-4 w-4" />
                  </div>
                  <div className="min-w-0 flex-1">
                    {isEditing ? (
                      <div className="flex max-w-md items-center gap-2">
                        <input
                          autoFocus
                          value={draftTitle}
                          onChange={(e) => setDraftTitle(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') handleRename(conv.id);
                            if (e.key === 'Escape') setEditingId(null);
                          }}
                          className="flex-1 rounded-lg border border-brand-400 bg-white px-2.5 py-1 text-sm text-slate-900 focus:outline-none dark:bg-[#0D121D] dark:text-white"
                        />
                        <button
                          type="button"
                          onClick={() => handleRename(conv.id)}
                          aria-label="Save title"
                          className="rounded-lg p-1.5 text-emerald-600 hover:bg-emerald-50 dark:text-emerald-400 dark:hover:bg-emerald-500/15"
                        >
                          <Check className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          aria-label="Cancel rename"
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      </div>
                    ) : (
                      <h3 className="truncate text-sm font-semibold text-slate-900 dark:text-white">
                        {conv.title}
                      </h3>
                    )}

                    {conv.last_message_preview && (
                      <p className="mt-1 truncate text-xs text-slate-500 dark:text-slate-400">
                        {conv.last_message_preview}
                      </p>
                    )}

                    <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                      <Badge tone="neutral">
                        {conv.message_count} message{conv.message_count === 1 ? '' : 's'}
                      </Badge>
                      {conv.model_name && <span className="font-mono">{conv.model_name}</span>}
                      <span>Updated {updatedLabel}</span>
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setEditingId(conv.id);
                      setDraftTitle(conv.title);
                    }}
                    title="Rename"
                    aria-label={`Rename ${conv.title}`}
                    className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 hover:text-slate-900 dark:border-slate-800 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-white"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(conv)}
                    title="Delete"
                    aria-label={`Delete ${conv.title}`}
                    className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 text-slate-500 hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 dark:border-slate-800 dark:text-slate-400 dark:hover:border-rose-500/30 dark:hover:bg-rose-500/10 dark:hover:text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                  <Link to={`/chat?c=${conv.id}`}>
                    <Button variant="secondary" size="sm">
                      Open
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Button>
                  </Link>
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
