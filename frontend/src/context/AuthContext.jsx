import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  fetchCurrentUser,
  loginUser,
  logoutUser,
  refreshAuthSession,
  registerUser,
  updateUserProfile,
} from '../api/auth.js';
import { registerUnauthorizedHandler, setAccessToken } from '../api/client.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [isInitializing, setIsInitializing] = useState(true);
  const bootstrapPromiseRef = useRef(null);

  // Clear local session state whenever the Axios interceptor fails to refresh a 401
  useEffect(() => {
    registerUnauthorizedHandler(() => {
      setAccessToken(null);
      setUser(null);
    });
    return () => registerUnauthorizedHandler(null);
  }, []);

  // Restore session on page refresh using the HttpOnly refresh token cookie
  useEffect(() => {
    let active = true;

    // Share a single in-flight refresh promise across React StrictMode double-mounts
    // so the rotated refresh cookie is never consumed twice, while still updating state on remount.
    if (!bootstrapPromiseRef.current) {
      bootstrapPromiseRef.current = refreshAuthSession()
        .then((session) => ({ session, error: null }))
        .catch((error) => ({ session: null, error }));
    }

    bootstrapPromiseRef.current.then(({ session }) => {
      if (!active) return;
      if (session?.user) {
        setUser(session.user);
      } else {
        setAccessToken(null);
        setUser(null);
      }
      setIsInitializing(false);
    });

    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (credentials) => {
    const data = await loginUser(credentials);
    setUser(data.user);
    return data.user;
  }, []);

  const register = useCallback(async (payload) => {
    const data = await registerUser(payload);
    setUser(data.user);
    return data.user;
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutUser();
    } finally {
      setUser(null);
    }
  }, []);

  const refreshUser = useCallback(async () => {
    const profile = await fetchCurrentUser();
    setUser(profile);
    return profile;
  }, []);

  const updateProfile = useCallback(async (payload) => {
    const updated = await updateUserProfile(payload);
    setUser(updated);
    return updated;
  }, []);

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isInitializing,
      login,
      register,
      logout,
      refreshUser,
      updateProfile,
    }),
    [user, isInitializing, login, register, logout, refreshUser, updateProfile]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
}
