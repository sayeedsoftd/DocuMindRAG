import { useEffect, useState } from 'react';
import {
  AlertCircle,
  Loader2,
  Monitor,
  Moon,
  Save,
  Sun,
} from 'lucide-react';
import { fetchUserSettings, saveUserSettings } from '../api/settings.js';
import { Badge } from '../components/ui/Badge.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card, CardHeader } from '../components/ui/Card.jsx';
import { PageHeader } from '../components/ui/PageHeader.jsx';
import { Skeleton } from '../components/ui/Skeleton.jsx';
import { useTheme } from '../context/ThemeContext.jsx';
import { useToast } from '../context/ToastContext.jsx';

const THEME_OPTIONS = [
  { id: 'light', label: 'Light', icon: Sun },
  { id: 'dark', label: 'Dark', icon: Moon },
  { id: 'system', label: 'System', icon: Monitor },
];

function ToggleRow({ id, title, description, checked, onChange }) {
  return (
    <label
      htmlFor={id}
      className="flex cursor-pointer items-start justify-between gap-4 rounded-xl border border-slate-200/80 bg-slate-50/60 p-4 transition-colors hover:border-brand-300 dark:border-slate-800 dark:bg-[#0D121D] dark:hover:border-brand-500/40"
    >
      <div>
        <div className="text-sm font-medium text-slate-900 dark:text-slate-100">{title}</div>
        <p className="mt-0.5 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
          {description}
        </p>
      </div>
      <input
        id={id}
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-1 h-4 w-4 shrink-0 rounded accent-brand-600"
      />
    </label>
  );
}

export function SettingsPage() {
  const { theme, setTheme, resolvedTheme } = useTheme();
  const toast = useToast();

  const [form, setForm] = useState(null);
  const [meta, setMeta] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    fetchUserSettings()
      .then((data) => {
        if (!active) return;
        const { meta: serverMeta, ...rest } = data;
        setForm(rest);
        setMeta(serverMeta || null);
      })
      .catch((err) => {
        if (active) setError(err?.message || 'Unable to load settings.');
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const updateField = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const handleSave = async (e) => {
    e.preventDefault();
    if (!form) return;

    const size = Number(form.chunk_size);
    const overlap = Number(form.chunk_overlap);
    if (overlap >= size) {
      toast.error('Chunk overlap must be strictly smaller than chunk size.');
      return;
    }

    setIsSaving(true);
    setError('');
    try {
      const updated = await saveUserSettings({
        embedding_model: form.embedding_model,
        gemini_model: form.gemini_model,
        retrieval_mode: form.retrieval_mode,
        top_k: Number(form.top_k),
        similarity_threshold: Number(form.similarity_threshold),
        rrf_k: Number(form.rrf_k),
        enable_reranking: Boolean(form.enable_reranking),
        enable_query_rewriting: Boolean(form.enable_query_rewriting),
        enable_contextual_retrieval: Boolean(form.enable_contextual_retrieval),
        chunk_size: size,
        chunk_overlap: overlap,
      });
      const { meta: serverMeta, ...rest } = updated;
      setForm(rest);
      setMeta(serverMeta || meta);
      toast.success('RAG pipeline settings saved to SQLite.');
    } catch (err) {
      const msg = err?.message || 'Failed to save settings.';
      setError(msg);
      toast.error(msg);
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings"
        description="Configure advanced RAG retrieval, fusion, chunking, models, and appearance preferences."
        badge="Persisted to SQLite"
        badgeTone="success"
      />

      {/* Appearance Theme */}
      <Card>
        <CardHeader
          title="Appearance"
          description={`Active theme: ${resolvedTheme}. Persisted locally in your browser.`}
        />
        <div className="mt-5 grid gap-3 sm:grid-cols-3">
          {THEME_OPTIONS.map((option) => {
            const Icon = option.icon;
            const active = theme === option.id;
            return (
              <button
                key={option.id}
                type="button"
                onClick={() => {
                  setTheme(option.id);
                  toast.info(`Switched theme to ${option.label}.`);
                }}
                className={`flex items-center gap-3 rounded-xl border px-4 py-3.5 text-left transition-all ${
                  active
                    ? 'border-brand-500 bg-brand-50/70 text-brand-700 ring-1 ring-brand-500/30 dark:border-brand-400 dark:bg-brand-500/15 dark:text-brand-200'
                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-800 dark:bg-[#0D121D] dark:text-slate-300 dark:hover:bg-[#161C2B]'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <div>
                  <div className="text-sm font-medium">{option.label}</div>
                  <div className="text-[11px] opacity-70">
                    {option.id === 'system' ? 'Match OS setting' : `Always ${option.id}`}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      </Card>

      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50/80 p-3.5 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {isLoading || !form ? (
        <Card className="space-y-4">
          <Skeleton className="h-5 w-48" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
        </Card>
      ) : (
        <form onSubmit={handleSave} className="space-y-6">
          {/* Retrieval & Hybrid Search */}
          <Card className="space-y-5">
            <CardHeader
              title="Retrieval & Hybrid Fusion"
              description="These settings immediately control every /api/rag/query and /api/chat/ask call."
            />

            <div className="grid gap-4 sm:grid-cols-3">
              {(meta?.retrieval_modes || [
                { id: 'hybrid', label: 'Hybrid (FAISS + BM25 + RRF)' },
                { id: 'semantic', label: 'Semantic (FAISS Cosine)' },
                { id: 'bm25', label: 'Keyword (Okapi BM25)' },
              ]).map((mode) => {
                const active = form.retrieval_mode === mode.id;
                return (
                  <button
                    key={mode.id}
                    type="button"
                    onClick={() => updateField('retrieval_mode', mode.id)}
                    className={`rounded-xl border px-4 py-3 text-left text-xs font-medium transition-all ${
                      active
                        ? 'border-brand-500 bg-brand-50/70 text-brand-700 ring-1 ring-brand-500/30 dark:border-brand-400 dark:bg-brand-500/15 dark:text-brand-200'
                        : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-800 dark:bg-[#0D121D] dark:text-slate-300'
                    }`}
                  >
                    <div className="font-mono text-[10px] uppercase opacity-70">{mode.id}</div>
                    <div className="mt-1 text-sm font-semibold">{mode.label}</div>
                  </button>
                );
              })}
            </div>

            <div className="grid gap-5 sm:grid-cols-3">
              <div>
                <div className="mb-1.5 flex justify-between text-xs font-medium text-slate-700 dark:text-slate-300">
                  <span>Top-K Chunks</span>
                  <span className="font-mono text-brand-600 dark:text-brand-400">{form.top_k}</span>
                </div>
                <input
                  type="range"
                  min={1}
                  max={20}
                  value={form.top_k}
                  onChange={(e) => updateField('top_k', Number(e.target.value))}
                  className="w-full accent-brand-600"
                />
              </div>

              <div>
                <div className="mb-1.5 flex justify-between text-xs font-medium text-slate-700 dark:text-slate-300">
                  <span>Similarity Threshold</span>
                  <span className="font-mono text-brand-600 dark:text-brand-400">
                    {Number(form.similarity_threshold).toFixed(2)}
                  </span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={0.95}
                  step={0.05}
                  value={form.similarity_threshold}
                  onChange={(e) => updateField('similarity_threshold', Number(e.target.value))}
                  className="w-full accent-brand-600"
                />
              </div>

              <div>
                <div className="mb-1.5 flex justify-between text-xs font-medium text-slate-700 dark:text-slate-300">
                  <span>RRF Constant (k)</span>
                  <span className="font-mono text-brand-600 dark:text-brand-400">{form.rrf_k}</span>
                </div>
                <input
                  type="range"
                  min={10}
                  max={150}
                  step={5}
                  value={form.rrf_k}
                  onChange={(e) => updateField('rrf_k', Number(e.target.value))}
                  className="w-full accent-brand-600"
                />
              </div>
            </div>

            <div className="grid gap-3 md:grid-cols-3">
              <ToggleRow
                id="toggle-rerank"
                title="Cross-Encoder Reranking"
                description="Re-scores top candidate chunks for precision (uses CrossEncoder or lexical fallback)."
                checked={form.enable_reranking}
                onChange={(val) => updateField('enable_reranking', val)}
              />
              <ToggleRow
                id="toggle-rewrite"
                title="Query Rewriting"
                description="Strips conversational filler and expands key domain terms before retrieval."
                checked={form.enable_query_rewriting}
                onChange={(val) => updateField('enable_query_rewriting', val)}
              />
              <ToggleRow
                id="toggle-contextual"
                title="Contextual Retrieval"
                description="Enriches retrieved chunks with adjacent neighbor excerpts from SQLite."
                checked={form.enable_contextual_retrieval}
                onChange={(val) => updateField('enable_contextual_retrieval', val)}
              />
            </div>
          </Card>

          {/* Chunking & Models */}
          <Card className="space-y-5">
            <CardHeader
              title="Chunking & Model Configuration"
              description="Chunk defaults apply to new PDF uploads unless overridden. API keys stay strictly server-side."
            />

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700 dark:text-slate-300">
                  Chunk Size (chars)
                </label>
                <input
                  type="number"
                  min={100}
                  max={4000}
                  value={form.chunk_size}
                  onChange={(e) => updateField('chunk_size', e.target.value)}
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-[#0D121D] dark:text-slate-100"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700 dark:text-slate-300">
                  Chunk Overlap (chars)
                </label>
                <input
                  type="number"
                  min={0}
                  max={Math.max(0, Number(form.chunk_size) - 1)}
                  value={form.chunk_overlap}
                  onChange={(e) => updateField('chunk_overlap', e.target.value)}
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-[#0D121D] dark:text-slate-100"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700 dark:text-slate-300">
                  Embedding Model
                </label>
                <select
                  value={form.embedding_model}
                  onChange={(e) => updateField('embedding_model', e.target.value)}
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-[#0D121D] dark:text-slate-100"
                >
                  {(meta?.embedding_models || [form.embedding_model]).map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700 dark:text-slate-300">
                  Gemini Model
                </label>
                <select
                  value={form.gemini_model}
                  onChange={(e) => updateField('gemini_model', e.target.value)}
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-[#0D121D] dark:text-slate-100"
                >
                  {(meta?.gemini_models || [form.gemini_model]).map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200/80 pt-4 dark:border-slate-800">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="text-slate-500 dark:text-slate-400">Server Environment:</span>
                <Badge tone={meta?.auth_secret_configured ? 'success' : 'warning'}>
                  SECRET_KEY {meta?.auth_secret_configured ? 'configured' : 'missing'}
                </Badge>
                <Badge tone={meta?.gemini_api_configured ? 'success' : 'warning'}>
                  GEMINI_API_KEY {meta?.gemini_api_configured ? 'configured' : 'not set'}
                </Badge>
              </div>

              <Button type="submit" variant="primary" size="md" disabled={isSaving}>
                {isSaving ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Saving...
                  </>
                ) : (
                  <>
                    <Save className="h-4 w-4" />
                    Save Settings
                  </>
                )}
              </Button>
            </div>
          </Card>
        </form>
      )}
    </div>
  );
}
