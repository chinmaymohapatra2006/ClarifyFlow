import type { Session } from "@supabase/supabase-js";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { configureApiAuth } from "../../api/client";
import { fetchStorageMode } from "../../api/health";
import { getSupabaseClient } from "../../lib/supabase";

export type ActiveStorageMode = "memory" | "supabase" | "unknown";

interface AuthContextValue {
  storageMode: ActiveStorageMode;
  authRequired: boolean;
  isLoading: boolean;
  session: Session | null;
  userEmail: string | null;
  authError: string | null;
  sessionExpiredNotice: string | null;
  clearAuthError: () => void;
  signIn: (email: string, password: string) => Promise<boolean>;
  signUp: (email: string, password: string) => Promise<{ ok: boolean; needsConfirmation: boolean }>;
  signOut: () => Promise<void>;
  refreshStorageMode: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [storageMode, setStorageMode] = useState<ActiveStorageMode>("unknown");
  const [authRequired, setAuthRequired] = useState(false);
  const [modeLoading, setModeLoading] = useState(true);
  const [authLoading, setAuthLoading] = useState(true);
  const [session, setSession] = useState<Session | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);
  const [sessionExpiredNotice, setSessionExpiredNotice] = useState<string | null>(null);

  const sessionRef = useRef<Session | null>(null);
  sessionRef.current = session;

  const refreshStorageMode = useCallback(async () => {
    setModeLoading(true);
    try {
      const mode = await fetchStorageMode();
      setStorageMode(mode.storage_backend);
      setAuthRequired(mode.auth_required);
    } catch {
      // If backend is unreachable, fall back to frontend Supabase config presence for gating
      const hasFrontendSupabase = getSupabaseClient() !== null;
      setStorageMode(hasFrontendSupabase ? "supabase" : "memory");
      setAuthRequired(hasFrontendSupabase);
    } finally {
      setModeLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshStorageMode();
  }, [refreshStorageMode]);

  useEffect(() => {
    const supabase = getSupabaseClient();
    if (!supabase) {
      setSession(null);
      setAuthLoading(false);
      return;
    }

    let mounted = true;
    void supabase.auth
      .getSession()
      .then(({ data, error }) => {
        if (!mounted) return;
        if (error) {
          setAuthError(error.message);
        }
        setSession(data.session ?? null);
        setAuthLoading(false);
      })
      .catch((err) => {
        if (!mounted) return;
        setAuthError(
          err instanceof Error ? err.message : "Unable to inspect authentication session."
        );
        setSession(null);
        setAuthLoading(false);
      });

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      if (!mounted) return;
      setSession(nextSession);
      if (nextSession) {
        setSessionExpiredNotice(null);
      }
    });

    return () => {
      mounted = false;
      subscription.unsubscribe();
    };
  }, []);

  useEffect(() => {
    configureApiAuth({
      getAccessToken: () => sessionRef.current?.access_token ?? null,
      refreshAccessToken: async () => {
        const client = getSupabaseClient();
        if (!client) {
          return null;
        }
        try {
          const { data, error } = await client.auth.refreshSession();
          if (error || !data.session?.access_token) {
            return null;
          }
          sessionRef.current = data.session;
          setSession(data.session);
          return data.session.access_token;
        } catch {
          return null;
        }
      },
      onUnauthorized: () => {
        if (authRequired) {
          try {
            window.sessionStorage?.removeItem("clarifyflow_active_project_v1");
            window.dispatchEvent(new CustomEvent("clarifyflow:session-cleared"));
          } catch {
            // Ignore storage/event failures in restricted contexts
          }
          setSession(null);
          setSessionExpiredNotice("Your session has expired or is invalid. Please sign in again.");
        }
      },
    });
  }, [authRequired]);

  const clearAuthError = useCallback(() => {
    setAuthError(null);
    setSessionExpiredNotice(null);
  }, []);

  const signIn = useCallback(async (email: string, password: string): Promise<boolean> => {
    const supabase = getSupabaseClient();
    if (!supabase) {
      setAuthError("Supabase client is not configured in frontend environment variables.");
      return false;
    }
    setAuthError(null);
    setSessionExpiredNotice(null);
    try {
      const { data, error } = await supabase.auth.signInWithPassword({ email, password });
      if (error) {
        setAuthError(error.message);
        return false;
      }
      setSession(data.session);
      return true;
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Unable to sign in.");
      return false;
    }
  }, []);

  const signUp = useCallback(
    async (
      email: string,
      password: string
    ): Promise<{ ok: boolean; needsConfirmation: boolean }> => {
      const supabase = getSupabaseClient();
      if (!supabase) {
        setAuthError("Supabase client is not configured in frontend environment variables.");
        return { ok: false, needsConfirmation: false };
      }
      setAuthError(null);
      try {
        const { data, error } = await supabase.auth.signUp({ email, password });
        if (error) {
          setAuthError(error.message);
          return { ok: false, needsConfirmation: false };
        }
        if (data.session) {
          setSession(data.session);
          return { ok: true, needsConfirmation: false };
        }
        return { ok: true, needsConfirmation: true };
      } catch (err) {
        setAuthError(err instanceof Error ? err.message : "Unable to create account.");
        return { ok: false, needsConfirmation: false };
      }
    },
    []
  );

  const signOut = useCallback(async () => {
    const supabase = getSupabaseClient();
    try {
      if (supabase) {
        await supabase.auth.signOut();
      }
    } catch {
      // Clear local session state even if remote signOut request fails.
    } finally {
      try {
        window.sessionStorage?.removeItem("clarifyflow_active_project_v1");
        window.dispatchEvent(new CustomEvent("clarifyflow:session-cleared"));
      } catch {
        // Ignore storage/event failures in restricted contexts
      }
      setAuthError(null);
      setSessionExpiredNotice(null);
      setSession(null);
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{
        storageMode,
        authRequired,
        isLoading: modeLoading || authLoading,
        session,
        userEmail: session?.user?.email ?? null,
        authError,
        sessionExpiredNotice,
        clearAuthError,
        signIn,
        signUp,
        signOut,
        refreshStorageMode,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useOptionalAuth(): AuthContextValue | null {
  return useContext(AuthContext);
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}
