import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileText,
  HelpCircle,
  MessageSquare,
  RefreshCw,
  UploadCloud,
} from 'lucide-react';
import { fetchDashboardStats } from '../api/dashboard.js';
import { formatBytes } from '../api/documents.js';
import { Badge } from '../components/ui/Badge.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card, CardHeader } from '../components/ui/Card.jsx';
import { EmptyState } from '../components/ui/EmptyState.jsx';
import { PageHeader } from '../components/ui/PageHeader.jsx';
import { Skeleton } from '../components/ui/Skeleton.jsx';
import { useTheme } from '../context/ThemeContext.jsx';

const BAR_COLORS = {
  indexed: '#10b981',
  processed: '#6366f1',
  processing: '#f59e0b',
  failed: '#f43f5e',
};

export function DashboardPage() {
  const { resolvedTheme } = useTheme();
  const isDark = resolvedTheme === 'dark';

  const [stats, setStats] = useState(null);
  const [days, setDays] = useState(14);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');

  const loadStats = useCallback(async () => {
    setIsLoading(true);
    setError('');
    try {
      const data = await fetchDashboardStats({ days });
      setStats(data);
    } catch (err) {
      setError(err?.message || 'Unable to load dashboard analytics.');
    } finally {
      setIsLoading(false);
    }
  }, [days]);

  useEffect(() => {
    loadStats();
  }, [loadStats]);

  const axisColor = isDark ? '#64748b' : '#94a3b8';
  const gridColor = isDark ? '#1e293b' : '#e2e8f0';
  const tooltipStyle = {
    backgroundColor: isDark ? '#111622' : '#ffffff',
    borderColor: isDark ? '#334155' : '#e2e8f0',
    borderRadius: '10px',
    fontSize: '12px',
    color: isDark ? '#f1f5f9' : '#0f172a',
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Analytics Dashboard"
        description="Real-time metrics, document processing status, and usage trends from SQLite."
        badge="Live SQLite Stats"
        badgeTone="success"
        actions={
          <>
            <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 dark:border-slate-800 dark:bg-[#111622]">
              {[7, 14, 30].map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setDays(d)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                    days === d
                      ? 'bg-brand-600 text-white dark:bg-brand-500'
                      : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white'
                  }`}
                >
                  {d}d
                </button>
              ))}
            </div>
            <Button variant="secondary" size="sm" onClick={loadStats} disabled={isLoading}>
              <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </>
        }
      />

      {error && (
        <div className="flex items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50/80 p-4 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
          <Button variant="secondary" size="sm" onClick={loadStats}>
            Retry
          </Button>
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        {isLoading
          ? Array.from({ length: 5 }).map((_, i) => (
              <Card key={i}>
                <Skeleton className="h-3 w-24" />
                <Skeleton className="mt-3 h-8 w-16" />
                <Skeleton className="mt-2 h-3 w-28" />
              </Card>
            ))
          : [
              {
                label: 'Total Documents',
                value: stats?.total_documents ?? 0,
                sub: `${stats?.total_pages ?? 0} pages · ${formatBytes(stats?.total_storage_bytes ?? 0)}`,
                icon: FileText,
                iconClass: 'text-brand-500',
              },
              {
                label: 'Processed / Ready',
                value: stats?.processed_documents ?? 0,
                sub: `${stats?.indexed_documents ?? 0} FAISS indexed`,
                icon: CheckCircle2,
                iconClass: 'text-emerald-500',
              },
              {
                label: 'Failed Documents',
                value: stats?.failed_documents ?? 0,
                sub: `${stats?.processing_documents ?? 0} in progress`,
                icon: AlertCircle,
                iconClass: (stats?.failed_documents ?? 0) > 0 ? 'text-rose-500' : 'text-slate-400',
              },
              {
                label: 'Conversations',
                value: stats?.total_conversations ?? 0,
                sub: `${stats?.total_chunks ?? 0} indexed chunks`,
                icon: MessageSquare,
                iconClass: 'text-indigo-500',
              },
              {
                label: 'Questions Asked',
                value: stats?.total_questions ?? 0,
                sub: `${stats?.total_answers ?? 0} grounded answers`,
                icon: HelpCircle,
                iconClass: 'text-sky-500',
              },
            ].map((kpi) => {
              const Icon = kpi.icon;
              return (
                <Card key={kpi.label}>
                  <div className="flex items-start justify-between">
                    <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
                      {kpi.label}
                    </span>
                    <Icon className={`h-4 w-4 ${kpi.iconClass}`} />
                  </div>
                  <p className="mt-2.5 font-mono text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">
                    {kpi.value}
                  </p>
                  <p className="mt-1 truncate text-[11px] text-slate-500 dark:text-slate-400">
                    {kpi.sub}
                  </p>
                </Card>
              );
            })}
      </div>

      {/* Charts Grid */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Usage Trends Area Chart */}
        <Card className="lg:col-span-8">
          <CardHeader
            title={`Usage Trends (Last ${days} Days)`}
            description="Daily questions asked and PDF documents uploaded."
          />
          <div className="mt-5 h-64 w-full">
            {isLoading ? (
              <Skeleton className="h-full w-full" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={stats?.usage_trends || []}>
                  <defs>
                    <linearGradient id="qGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#6366f1" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
                    </linearGradient>
                    <linearGradient id="dGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                  <XAxis
                    dataKey="label"
                    tick={{ fill: axisColor, fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    allowDecimals={false}
                    tick={{ fill: axisColor, fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip contentStyle={tooltipStyle} />
                  <Area
                    type="monotone"
                    dataKey="questions"
                    name="Questions"
                    stroke="#6366f1"
                    strokeWidth={2}
                    fillOpacity={1}
                    fill="url(#qGrad)"
                  />
                  <Area
                    type="monotone"
                    dataKey="documents"
                    name="Uploads"
                    stroke="#10b981"
                    strokeWidth={2}
                    fillOpacity={1}
                    fill="url(#dGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>

        {/* Document Processing Breakdown Bar Chart */}
        <Card className="lg:col-span-4">
          <CardHeader
            title="Document Status"
            description="Processing & indexing pipeline counts."
          />
          <div className="mt-5 h-64 w-full">
            {isLoading ? (
              <Skeleton className="h-full w-full" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={stats?.status_breakdown || []} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke={gridColor} horizontal={false} />
                  <XAxis
                    type="number"
                    allowDecimals={false}
                    tick={{ fill: axisColor, fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    type="category"
                    dataKey="label"
                    width={82}
                    tick={{ fill: axisColor, fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip contentStyle={tooltipStyle} />
                  <Bar dataKey="count" name="Documents" radius={[0, 6, 6, 0]}>
                    {(stats?.status_breakdown || []).map((entry) => (
                      <Cell
                        key={entry.status}
                        fill={BAR_COLORS[entry.status] || '#6366f1'}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
      </div>

      {/* Recent Activity */}
      <Card>
        <CardHeader
          title="Recent Activity"
          description="Latest document uploads and AI chat conversations."
          action={
            <div className="flex items-center gap-2">
              <Link to="/documents">
                <Button variant="secondary" size="sm">
                  <UploadCloud className="h-3.5 w-3.5" />
                  Upload PDF
                </Button>
              </Link>
              <Link to="/chat">
                <Button variant="primary" size="sm">
                  Ask AI
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </Link>
            </div>
          }
        />

        <div className="mt-4">
          {isLoading ? (
            <div className="space-y-3">
              {Array.from({ length: 4 }).map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : !stats?.recent_activity?.length ? (
            <EmptyState
              icon={FileText}
              title="No workspace activity yet"
              description="Upload your first PDF document or start a conversation in AI Chat to see real-time analytics populate here."
              className="border-none bg-transparent py-8 dark:bg-transparent"
            />
          ) : (
            <div className="divide-y divide-slate-200/70 dark:divide-slate-800">
              {stats.recent_activity.map((item) => {
                const isDoc = item.kind === 'document';
                const statusTone =
                  item.status === 'indexed' || item.status === 'processed'
                    ? 'success'
                    : item.status === 'failed'
                      ? 'danger'
                      : 'neutral';

                return (
                  <Link
                    key={item.id}
                    to={item.link}
                    className="flex items-center justify-between gap-4 py-3 transition-colors hover:bg-slate-50/70 dark:hover:bg-slate-800/30"
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-brand-600 dark:bg-slate-800 dark:text-brand-400">
                        {isDoc ? (
                          <FileText className="h-4 w-4" />
                        ) : (
                          <MessageSquare className="h-4 w-4" />
                        )}
                      </div>
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                          {item.title}
                        </p>
                        <p className="truncate text-xs text-slate-500 dark:text-slate-400">
                          {item.subtitle}
                        </p>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-3">
                      {item.status && <Badge tone={statusTone}>{item.status}</Badge>}
                      <span className="hidden text-[11px] text-slate-400 sm:inline">
                        {new Date(item.timestamp).toLocaleDateString(undefined, {
                          month: 'short',
                          day: 'numeric',
                        })}
                      </span>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
