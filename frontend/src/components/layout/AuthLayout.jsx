import { Link, Outlet } from 'react-router-dom';
import { Cpu, Database, ShieldCheck } from 'lucide-react';
import { BrandMark } from '../ui/BrandMark.jsx';
import { ThemeToggle } from '../ui/ThemeToggle.jsx';

const HIGHLIGHTS = [
  {
    icon: Cpu,
    title: 'Zero-Framework RAG Engine',
    description: 'Custom chunking, Sentence Transformers embeddings, and FAISS search built from scratch.',
  },
  {
    icon: Database,
    title: 'Local-First SQLite + SQLAlchemy',
    description: 'Structured ORM models with Alembic migrations and strict foreign-key integrity.',
  },
  {
    icon: ShieldCheck,
    title: 'Environment-Driven Security',
    description: 'API keys and JWT secrets are strictly injected via environment variables.',
  },
];

export function AuthLayout() {
  return (
    <div className="grid min-h-screen bg-slate-50 text-slate-900 lg:grid-cols-12 dark:bg-[#090C12] dark:text-slate-100">
      {/* Left branding panel */}
      <div className="relative hidden flex-col justify-between border-r border-slate-200/80 bg-white p-10 lg:col-span-5 lg:flex xl:p-12 dark:border-slate-800/80 dark:bg-[#0D111A]">
        <div className="flex items-center justify-between">
          <Link to="/dashboard">
            <BrandMark />
          </Link>
        </div>

        <div className="space-y-8">
          <div>
            <p className="font-mono text-xs font-medium tracking-wider text-brand-600 uppercase dark:text-brand-400">
              AI Document Intelligence
            </p>
            <h1 className="mt-3 text-3xl font-semibold tracking-tight text-slate-900 dark:text-white">
              Query your private knowledge base with grounded citations.
            </h1>
            <p className="mt-3 text-sm leading-relaxed text-slate-500 dark:text-slate-400">
              A clean, transparent Retrieval-Augmented Generation platform engineered with
              FastAPI, SQLAlchemy, FAISS, Sentence Transformers, and Google Gemini.
            </p>
          </div>

          <div className="space-y-4">
            {HIGHLIGHTS.map((item) => {
              const Icon = item.icon;
              return (
                <div key={item.title} className="flex gap-3">
                  <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-brand-600 dark:border-slate-800 dark:bg-[#131926] dark:text-brand-400">
                    <Icon className="h-4 w-4" />
                  </div>
                  <div>
                    <h2 className="text-sm font-medium text-slate-900 dark:text-slate-100">
                      {item.title}
                    </h2>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                      {item.description}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <p className="text-xs text-slate-400 dark:text-slate-500">
          Argon2id hashing · JWT access token · HttpOnly refresh cookie session.
        </p>
      </div>

      {/* Right form panel */}
      <div className="flex flex-col lg:col-span-7">
        <div className="flex items-center justify-end px-6 py-4">
          <ThemeToggle />
        </div>

        <div className="flex flex-1 items-center justify-center px-6 py-8">
          <div className="w-full max-w-md">
            <Outlet />
          </div>
        </div>
      </div>
    </div>
  );
}
