import { AlertCircle, AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";

export type ToastTone = "success" | "info" | "warning" | "error";

export interface ToastInput {
  id?: string;
  tone: ToastTone;
  title: string;
  message?: string;
  durationMs?: number;
}

interface ToastItem extends ToastInput {
  id: string;
}

interface ToastContextValue {
  notify: (toast: ToastInput) => void;
  dismiss: (id: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

const TONE_STYLES: Record<ToastTone, string> = {
  success:
    "border-[var(--cf-success-border)] bg-[var(--cf-success-bg)] text-[var(--cf-success-text)]",
  info: "border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] text-[var(--cf-info-text)]",
  warning:
    "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)]",
  error: "border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)]",
};

function ToastIcon({ tone }: { tone: ToastTone }) {
  switch (tone) {
    case "success":
      return <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />;
    case "warning":
      return <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />;
    case "error":
      return <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />;
    default:
      return <Info className="h-4 w-4 shrink-0" aria-hidden="true" />;
  }
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const counterRef = useRef(0);

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const notify = useCallback(
    ({ id, tone, title, message, durationMs = 4500 }: ToastInput) => {
      const resolvedId = id ?? `toast-${++counterRef.current}`;

      setToasts((prev) => {
        if (id && prev.some((item) => item.id === id)) {
          return prev;
        }
        return [...prev, { id: resolvedId, tone, title, message, durationMs }];
      });

      if (durationMs > 0) {
        window.setTimeout(() => {
          dismiss(resolvedId);
        }, durationMs);
      }
    },
    [dismiss]
  );

  return (
    <ToastContext.Provider value={{ notify, dismiss }}>
      {children}
      <div
        aria-live="polite"
        aria-label="Notifications"
        className="pointer-events-none fixed right-4 bottom-4 z-[var(--cf-z-toast)] flex w-[calc(100vw-2rem)] max-w-sm flex-col gap-2"
      >
        {toasts.map((toast) => (
          <div
            key={toast.id}
            role={toast.tone === "error" ? "alert" : "status"}
            className={`pointer-events-auto flex items-start gap-3 rounded-[var(--cf-radius-lg)] border p-3.5 shadow-[var(--cf-shadow-md)] ${TONE_STYLES[toast.tone]}`}
          >
            <ToastIcon tone={toast.tone} />
            <div className="min-w-0 flex-1 space-y-0.5">
              <p className="text-sm font-semibold">{toast.title}</p>
              {toast.message && <p className="text-xs opacity-90">{toast.message}</p>}
            </div>
            <button
              type="button"
              aria-label={`Dismiss ${toast.title}`}
              onClick={() => dismiss(toast.id)}
              className="rounded p-1 opacity-75 hover:opacity-100 cursor-pointer"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error("useToast must be used within a ToastProvider.");
  }
  return ctx;
}
