import { useState } from 'react';
import {
  Check,
  MessageSquare,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { Button } from '../ui/Button.jsx';

export function ConversationSidebar({
  conversations,
  activeId,
  search,
  onSearchChange,
  onSelect,
  onNewChat,
  onRename,
  onDelete,
  mobileOpen,
  onCloseMobile,
}) {
  const [editingId, setEditingId] = useState(null);
  const [draftTitle, setDraftTitle] = useState('');

  const startRename = (conv, e) => {
    e.stopPropagation();
    setEditingId(conv.id);
    setDraftTitle(conv.title);
  };

  const commitRename = async (convId) => {
    const trimmed = draftTitle.trim();
    setEditingId(null);
    if (!trimmed) return;
    await onRename(convId, trimmed);
  };

  const panelContent = (
    <div className="flex h-full flex-col border-r border-slate-200/80 bg-white dark:border-slate-800/90 dark:bg-[#0D111A]">
      <div className="flex items-center justify-between gap-2 border-b border-slate-200/80 p-3 dark:border-slate-800/90">
        <Button
          variant="primary"
          size="sm"
          onClick={() => {
            onNewChat();
            onCloseMobile?.();
          }}
          className="flex-1"
        >
          <Plus className="h-3.5 w-3.5" />
          New Chat
        </Button>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close conversations panel"
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 lg:hidden dark:hover:bg-slate-800"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="p-3 pb-2">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            placeholder="Filter chats..."
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pr-2.5 pl-8 text-xs text-slate-800 placeholder:text-slate-400 focus:border-brand-500 focus:bg-white focus:outline-none dark:border-slate-800 dark:bg-[#111622] dark:text-slate-200 dark:placeholder:text-slate-500"
          />
        </div>
      </div>

      <div className="flex-1 space-y-1 overflow-y-auto px-2 pb-3">
        {conversations.length === 0 ? (
          <p className="px-3 py-6 text-center text-xs text-slate-400 dark:text-slate-500">
            No conversations yet. Ask a question to start.
          </p>
        ) : (
          conversations.map((conv) => {
            const isActive = conv.id === activeId;
            const isEditing = editingId === conv.id;

            return (
              <div
                key={conv.id}
                onClick={() => {
                  if (!isEditing) {
                    onSelect(conv.id);
                    onCloseMobile?.();
                  }
                }}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !isEditing) {
                    onSelect(conv.id);
                    onCloseMobile?.();
                  }
                }}
                className={`group flex items-center gap-2 rounded-lg px-2.5 py-2 text-xs transition-colors ${
                  isActive
                    ? 'bg-brand-50 text-brand-700 dark:bg-brand-500/15 dark:text-brand-200'
                    : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-slate-100'
                }`}
              >
                <MessageSquare className="h-3.5 w-3.5 shrink-0 opacity-75" />

                {isEditing ? (
                  <div
                    className="flex min-w-0 flex-1 items-center gap-1"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <input
                      autoFocus
                      value={draftTitle}
                      onChange={(e) => setDraftTitle(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') commitRename(conv.id);
                        if (e.key === 'Escape') setEditingId(null);
                      }}
                      className="min-w-0 flex-1 rounded border border-brand-400 bg-white px-1.5 py-0.5 text-xs text-slate-900 focus:outline-none dark:bg-[#0D121D] dark:text-white"
                    />
                    <button
                      type="button"
                      onClick={() => commitRename(conv.id)}
                      aria-label="Save title"
                      className="rounded p-0.5 text-emerald-600 hover:bg-emerald-50 dark:text-emerald-400 dark:hover:bg-emerald-500/15"
                    >
                      <Check className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ) : (
                  <>
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium">{conv.title}</div>
                      {conv.message_count > 0 && (
                        <div className="text-[10px] opacity-60">
                          {conv.message_count} msg{conv.message_count === 1 ? '' : 's'}
                        </div>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover:opacity-100">
                      <button
                        type="button"
                        onClick={(e) => startRename(conv, e)}
                        aria-label={`Rename ${conv.title}`}
                        className="rounded p-1 hover:bg-slate-200/80 dark:hover:bg-slate-700"
                      >
                        <Pencil className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDelete(conv);
                        }}
                        aria-label={`Delete ${conv.title}`}
                        className="rounded p-1 hover:bg-rose-100 hover:text-rose-600 dark:hover:bg-rose-500/20 dark:hover:text-rose-400"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  </>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop inline panel */}
      <div className="hidden w-64 shrink-0 lg:block">{panelContent}</div>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-950/50 backdrop-blur-[2px] lg:hidden"
          onClick={onCloseMobile}
        />
      )}
      <div
        className={`fixed inset-y-0 left-0 z-50 w-72 transition-transform duration-200 lg:hidden ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {panelContent}
      </div>
    </>
  );
}
