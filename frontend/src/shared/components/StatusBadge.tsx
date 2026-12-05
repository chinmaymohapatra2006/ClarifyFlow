import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  HelpCircle,
  SearchX,
  ShieldAlert,
  ShieldCheck,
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
  | "approved"
  | "rejected";

const STATUS_CONFIG: Record<
  DomainStatusKind,
  { label: string; classes: string; icon: ReactNode }
> = {
  confirmed: {
    label: "Confirmed",
    classes:
      "border-[var(--cf-success-border)] bg-[var(--cf-success-bg)] text-[var(--cf-success-text)]",
    icon: <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />,
  },
  unclear: {
    label: "Unclear",
    classes:
      "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)]",
    icon: <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />,
  },
  missing: {
    label: "Missing",
    classes:
      "border-[var(--cf-border-strong)] bg-[var(--cf-surface-muted)] text-[var(--cf-text-secondary)]",
    icon: <SearchX className="h-3.5 w-3.5" aria-hidden="true" />,
  },
  conflict: {
    label: "Conflict",
    classes:
      "border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)]",
    icon: <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />,
  },
  pending_review: {
    label: "Pending review",
    classes: "border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] text-[var(--cf-info-text)]",
    icon: <Clock className="h-3.5 w-3.5" aria-hidden="true" />,
  },
  awaiting_approval: {
    label: "Awaiting approval",
    classes:
      "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)]",
    icon: <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />,
  },
  approved: {
    label: "Approved",
    classes:
      "border-[var(--cf-success-border)] bg-[var(--cf-success-bg)] text-[var(--cf-success-text)]",
    icon: <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />,
  },
  rejected: {
    label: "Rejected",
    classes:
      "border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)]",
    icon: <XCircle className="h-3.5 w-3.5" aria-hidden="true" />,
  },
};

export function StatusBadge({ status }: { status: DomainStatusKind }) {
  const config = STATUS_CONFIG[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${config.classes}`}
    >
      {config.icon}
      <span>{config.label}</span>
    </span>
  );
}
