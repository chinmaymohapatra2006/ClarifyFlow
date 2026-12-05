import type { ReactNode } from "react";

type BadgeTone = "neutral" | "success" | "warning" | "error";

interface BadgeProps {
  tone?: BadgeTone;
  children: ReactNode;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral:
    "bg-[var(--cf-surface-muted)] text-[var(--cf-text-secondary)] border-[var(--cf-border)]",
  success:
    "bg-[var(--cf-success-bg)] text-[var(--cf-success-text)] border-[var(--cf-success-border)]",
  warning:
    "bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)] border-[var(--cf-warning-border)]",
  error:
    "bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)] border-[var(--cf-danger-border)]",
};

export function Badge({ tone = "neutral", children }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}
