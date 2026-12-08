import { Lock, LogIn, UserPlus } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { getSupabaseClient } from "../../lib/supabase";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import { ErrorState, LoadingIndicator } from "../../shared/components/Feedback";
import { FormField, Input } from "../../shared/components/FormControls";
import { useToast } from "../../shared/components/ToastContext";
import { useAuth } from "./AuthContext";

export function AuthPanel() {
  const { notify } = useToast();
  const { authError, sessionExpiredNotice, clearAuthError, signIn, signUp } = useAuth();

  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const supabaseConfigured = getSupabaseClient() !== null;

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) return;
    setLocalError(null);
    clearAuthError();

    if (!email.trim() || !password) {
      setLocalError("Enter both your email address and password.");
      return;
    }

    setSubmitting(true);
    try {
      if (mode === "signin") {
        const ok = await signIn(email.trim(), password);
        if (ok) {
          notify({ tone: "success", title: "Signed in successfully" });
        }
      } else {
        const result = await signUp(email.trim(), password);
        if (result.ok) {
          notify({
            tone: "success",
            title: result.needsConfirmation
              ? "Account created — check your email to confirm"
              : "Account created and signed in",
          });
        }
      }
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : "Unable to authenticate.");
    } finally {
      setSubmitting(false);
    }
  };

  if (!supabaseConfigured) {
    return (
      <Card
        title="Authentication Configuration Required"
        subtitle="The backend requires Supabase authentication, but frontend Supabase environment variables are not configured."
      >
        <ErrorState
          title="Missing VITE_SUPABASE_URL or VITE_SUPABASE_PUBLISHABLE_KEY"
          message="Configure public Supabase Auth environment variables in frontend/.env.local to sign in."
        />
      </Card>
    );
  }

  return (
    <div className="mx-auto max-w-md">
      <Card
        title={mode === "signin" ? "Sign in to ClarifyFlow" : "Create ClarifyFlow Account"}
        subtitle="Persistent project storage is protected by Supabase Auth and PostgreSQL Row Level Security."
      >
        <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
          {sessionExpiredNotice && (
            <ErrorState title="Session expired" message={sessionExpiredNotice} />
          )}
          {(localError || authError) && (
            <ErrorState
              title="Authentication failed"
              message={localError ?? authError ?? "Unable to sign in."}
            />
          )}

          <FormField label="Email" required>
            {({ id }) => (
              <Input
                id={id}
                type="email"
                autoComplete="email"
                disabled={submitting}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
              />
            )}
          </FormField>

          <FormField label="Password" required>
            {({ id }) => (
              <Input
                id={id}
                type="password"
                autoComplete={mode === "signin" ? "current-password" : "new-password"}
                disabled={submitting}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
              />
            )}
          </FormField>

          <div className="flex flex-col gap-2 pt-1">
            <Button type="submit" variant="primary" isLoading={submitting}>
              {mode === "signin" ? (
                <>
                  <LogIn className="h-4 w-4" aria-hidden="true" />
                  <span>Sign In</span>
                </>
              ) : (
                <>
                  <UserPlus className="h-4 w-4" aria-hidden="true" />
                  <span>Create Account</span>
                </>
              )}
            </Button>

            <Button
              variant="ghost"
              size="sm"
              disabled={submitting}
              onClick={() => {
                clearAuthError();
                setLocalError(null);
                setMode((prev) => (prev === "signin" ? "signup" : "signin"));
              }}
            >
              {mode === "signin" ? "Need an account? Sign up" : "Already have an account? Sign in"}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}

export function RequireAuthGate({ children }: { children: ReactNode }) {
  const { authRequired, isLoading, session } = useAuth();

  if (isLoading) {
    return (
      <Card>
        <LoadingIndicator label="Checking authentication and persistence mode…" />
      </Card>
    );
  }

  if (authRequired && !session) {
    return (
      <div className="space-y-4">
        <div className="flex items-center gap-2 text-xs text-[var(--cf-text-muted)]">
          <Lock className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Sign in to access your private saved projects.</span>
        </div>
        <AuthPanel />
      </div>
    );
  }

  return <>{children}</>;
}
