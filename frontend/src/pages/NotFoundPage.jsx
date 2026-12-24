import { Link } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { Button } from '../components/ui/Button.jsx';

export function NotFoundPage() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-6 text-center dark:bg-[#090C12]">
      <span className="font-mono text-xs font-medium text-brand-600 dark:text-brand-400">
        ERROR 404
      </span>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-900 dark:text-white">
        Page not found
      </h1>
      <p className="mt-2 max-w-sm text-sm text-slate-500 dark:text-slate-400">
        The route you requested does not exist in this workspace.
      </p>
      <Link to="/dashboard" className="mt-6">
        <Button variant="primary" size="md">
          <ArrowLeft className="h-4 w-4" />
          Return to Dashboard
        </Button>
      </Link>
    </div>
  );
}
