import { createContext, useContext, useEffect, useMemo, useState } from 'react';

const STORAGE_KEY = 'rag-theme';
const ThemeContext = createContext(null);

function resolveIsDark(mode) {
  if (mode === 'dark') return true;
  if (mode === 'light') return false;
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'light' || saved === 'dark' || saved === 'system') {
        return saved;
      }
    } catch {
      // Ignore storage errors in restricted environments
    }
    return 'system';
  });

  const [resolvedTheme, setResolvedTheme] = useState(() =>
    resolveIsDark(theme) ? 'dark' : 'light'
  );

  useEffect(() => {
    const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');

    const applyTheme = () => {
      const isDark = resolveIsDark(theme);
      const next = isDark ? 'dark' : 'light';
      setResolvedTheme(next);
      document.documentElement.classList.toggle('dark', isDark);
    };

    applyTheme();

    try {
      localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      // Ignore storage errors
    }

    if (theme === 'system') {
      mediaQuery.addEventListener('change', applyTheme);
      return () => mediaQuery.removeEventListener('change', applyTheme);
    }
    return undefined;
  }, [theme]);

  const toggleTheme = () => {
    setTheme((prev) => {
      const currentlyDark = resolveIsDark(prev);
      return currentlyDark ? 'light' : 'dark';
    });
  };

  const value = useMemo(
    () => ({ theme, resolvedTheme, setTheme, toggleTheme }),
    [theme, resolvedTheme]
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error('useTheme must be used within a ThemeProvider');
  }
  return ctx;
}
