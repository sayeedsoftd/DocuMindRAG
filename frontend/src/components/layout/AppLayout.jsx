import { useState } from 'react';
import { Outlet } from 'react-router-dom';
import { useHealthCheck } from '../../hooks/useHealthCheck.js';
import { Navbar } from './Navbar.jsx';
import { Sidebar } from './Sidebar.jsx';

export function AppLayout() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const health = useHealthCheck({ autoCheck: true });

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900 dark:bg-[#090C12] dark:text-slate-100">
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Navbar
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          health={health}
        />

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <Outlet context={{ health }} />
        </main>

        <footer className="border-t border-slate-200/70 px-4 py-3 text-center text-xs text-slate-400 sm:px-6 dark:border-slate-800/70 dark:text-slate-500">
          RAG from Scratch — AI Document Intelligence Platform · React, FastAPI, SQLite, FAISS & Gemini
        </footer>
      </div>
    </div>
  );
}
