import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ChevronRight, LogOut, Menu, RefreshCw } from 'lucide-react';
import { ROUTE_TITLES } from '../../config/navigation.js';
import { useAuth } from '../../context/AuthContext.jsx';
import { StatusIndicator } from '../ui/StatusIndicator.jsx';
import { ThemeToggle } from '../ui/ThemeToggle.jsx';

function getInitials(name = '') {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || '')
    .join('') || 'U';
}

export function Navbar({ onOpenMobileMenu, health }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();

  const routeMeta = ROUTE_TITLES[location.pathname] ?? {
    title: 'Workspace',
    section: 'Platform',
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-slate-200/80 bg-white/85 px-4 backdrop-blur-md sm:px-6 dark:border-slate-800/90 dark:bg-[#0D111A]/85">
      {/* Left: mobile trigger + breadcrumb */}
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 hover:bg-slate-100 lg:hidden dark:border-slate-800 dark:bg-[#111622] dark:text-slate-300 dark:hover:bg-slate-800"
        >
          <Menu className="h-4 w-4" />
        </button>

        <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-sm">
          <span className="hidden text-slate-400 sm:inline dark:text-slate-500">
            {routeMeta.section}
          </span>
          <ChevronRight className="hidden h-3.5 w-3.5 text-slate-400 sm:inline dark:text-slate-600" />
          <span className="truncate font-semibold text-slate-900 dark:text-white">
            {routeMeta.title}
          </span>
        </nav>
      </div>

      {/* Right: API status, refresh, theme toggle, profile, logout */}
      <div className="flex shrink-0 items-center gap-2">
        <div className="hidden items-center gap-1.5 sm:flex">
          <StatusIndicator status={health.status} latencyMs={health.data?.latencyMs} />
          <button
            type="button"
            onClick={health.refresh}
            disabled={health.status === 'checking'}
            title="Re-check backend connectivity"
            aria-label="Re-check backend connectivity"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 disabled:opacity-50 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-white"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${health.status === 'checking' ? 'animate-spin' : ''}`}
            />
          </button>
        </div>

        <ThemeToggle />

        <Link
          to="/profile"
          aria-label="Open profile"
          className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-100 dark:border-slate-800 dark:bg-[#111622] dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <span className="flex h-5 w-5 items-center justify-center rounded-full bg-brand-600 text-[10px] font-semibold text-white dark:bg-brand-500">
            {getInitials(user?.full_name)}
          </span>
          <span className="hidden max-w-[140px] truncate md:inline">
            {user?.full_name || 'Account'}
          </span>
        </Link>

        <button
          type="button"
          onClick={handleLogout}
          title="Sign out"
          aria-label="Sign out"
          className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition-colors hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 dark:border-slate-800 dark:bg-[#111622] dark:text-slate-400 dark:hover:border-rose-500/30 dark:hover:bg-rose-500/10 dark:hover:text-rose-400"
        >
          <LogOut className="h-4 w-4" />
        </button>
      </div>
    </header>
  );
}
