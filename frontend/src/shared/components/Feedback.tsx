import { AlertCircle, Inbox, Loader2, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "./Button";

export function LoadingIndicator({ label = "Loading…" }: { label?: string }) {
  return (
    <div
      role="status"
      className="inline-flex items-center gap-2 text-sm text-[var(--cf-text-secondary)]"
    >
      <Loader2 className="h-4 w-4 animate-spin text-[var(--cf-primary)]" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`animate-pulse rounded-[var(--cf-radius-sm)] bg-[var(--cf-surface-muted)] ${className}`}
    />
  );
}

export interface EmptyStateProps {
  title: string;
  description: string;
  action?: ReactNode;
}

export function EmptyState({ title, description, action }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center rounded-[var(--cf-radius-lg)] border border-dashed border-[var(--cf-border-strong)] bg-[var(--cf-surface-muted)]/50 px-6 py-10 text-center">
      <Inbox className="h-8 w-8 text-[var(--cf-text-muted)]" aria-hidden="true" />
      <h3 className="mt-3 text-sm font-semibold text-[var(--cf-text-primary)]">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-[var(--cf-text-secondary)]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export interface ErrorStateProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
}

export function ErrorState({
  title = "Something went wrong",
  message,
  onRetry,
  retryLabel = "Retry",
}: ErrorStateProps) {
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-[var(--cf-radius-lg)] border border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] p-4 text-[var(--cf-danger-text)] sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
        <div className="space-y-0.5">
          <p className="text-sm font-semibold">{title}</p>
          <p className="text-xs opacity-90">{message}</p>
        </div>
      </div>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry} className="shrink-0">
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{retryLabel}</span>
        </Button>
      )}
    </div>
  );
}
