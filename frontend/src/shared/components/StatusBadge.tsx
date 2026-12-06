import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  HelpCircle,
  Loader2,
  Lock,
  PauseCircle,
  PlayCircle,
  SearchX,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  XCircle,
} from "lucide-react";
import type { ReactNode } from "react";

export type DomainStatusKind =
  | "confirmed"
  | "unclear"
  | "missing"
  | "conflict"
  | "pending_review"
  | "awaiting_approval"
  | "not_approved"
  | "approved"
  | "rejected"
  | "ready"
  | "running"
  | "completed"
  | "failed"
  | "stale"
  | "blocked"
  | "deferred"
  | "unanswered"
  | "response_recorded";

const STATUS_CONFIG: Record<DomainStatusKind, { label: string; classes: string; icon: ReactNode }> =
  {
    confirmed: {
      label: "Confirmed",
      classes: "border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] text-[var(--cf-info-text)]",
      icon: <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    unclear: {
      label: "Unclear",
      classes:
        "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)]",
      icon: <HelpCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    missing: {
      label: "Missing",
      classes:
        "border-[var(--cf-border-strong)] bg-[var(--cf-surface-muted)] text-[var(--cf-text-secondary)]",
      icon: <SearchX className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    conflict: {
      label: "Conflict",
      classes:
        "border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)]",
      icon: <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    pending_review: {
      label: "Pending review",
      classes: "border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] text-[var(--cf-info-text)]",
      icon: <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    awaiting_approval: {
      label: "Awaiting approval",
      classes:
        "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)]",
      icon: <ShieldAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    not_approved: {
      label: "Not approved",
      classes:
        "border-[var(--cf-border-strong)] bg-[var(--cf-surface-muted)] text-[var(--cf-text-secondary)]",
      icon: <ShieldOff className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    approved: {
      label: "Approved",
      classes:
        "border-[var(--cf-success-border)] bg-[var(--cf-success-bg)] text-[var(--cf-success-text)]",
      icon: <ShieldCheck className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    rejected: {
      label: "Rejected",
      classes:
        "border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)]",
      icon: <XCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    ready: {
      label: "Ready",
      classes: "border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] text-[var(--cf-info-text)]",
      icon: <PlayCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    running: {
      label: "Running",
      classes:
        "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)]",
      icon: <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />,
    },
    completed: {
      label: "Completed",
      classes:
        "border-[var(--cf-success-border)] bg-[var(--cf-success-bg)] text-[var(--cf-success-text)]",
      icon: <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    failed: {
      label: "Failed",
      classes:
        "border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)]",
      icon: <XCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    stale: {
      label: "Stale",
      classes:
        "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)]",
      icon: <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    blocked: {
      label: "Blocked",
      classes: "border-[var(--cf-border)] bg-[var(--cf-surface-muted)] text-[var(--cf-text-muted)]",
      icon: <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    deferred: {
      label: "Deferred",
      classes:
        "border-[var(--cf-border-strong)] bg-[var(--cf-surface-muted)] text-[var(--cf-text-secondary)]",
      icon: <PauseCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    unanswered: {
      label: "Unanswered",
      classes:
        "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)]",
      icon: <HelpCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
    response_recorded: {
      label: "Response recorded",
      classes: "border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] text-[var(--cf-info-text)]",
      icon: <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    },
  };

export function StatusBadge({
  status,
  labelOverride,
}: {
  status: DomainStatusKind;
  labelOverride?: string;
}) {
  const config = STATUS_CONFIG[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${config.classes}`}
    >
      {config.icon}
      <span>{labelOverride ?? config.label}</span>
    </span>
  );
}
