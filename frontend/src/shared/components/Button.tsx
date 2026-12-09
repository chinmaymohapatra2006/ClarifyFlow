import { Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";

export type ButtonVariant =
  "primary" | "secondary" | "soft" | "outline" | "ghost" | "dangerOutline" | "destructive";
export type ButtonSize = "sm" | "md" | "lg" | "icon";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  isLoading?: boolean;
  ref?: Ref<HTMLButtonElement>;
  children: ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-[var(--cf-primary)] text-[var(--cf-primary-foreground)] hover:bg-[var(--cf-primary-hover)] border-transparent shadow-xs",
  secondary:
    "bg-[var(--cf-surface-muted)] text-[var(--cf-text-primary)] hover:bg-[var(--cf-border)] border-transparent",
  soft: "bg-[var(--cf-primary-subtle)] text-[var(--cf-primary)] hover:bg-[#e0e7ff] dark:hover:bg-[#312e81]/60 border-[var(--cf-primary)]/20",
  outline:
    "bg-[var(--cf-surface)] text-[var(--cf-text-primary)] hover:bg-[var(--cf-surface-hover)] border-[var(--cf-border-strong)]",
  ghost:
    "bg-transparent text-[var(--cf-text-secondary)] hover:bg-[var(--cf-surface-muted)] border-transparent",
  dangerOutline:
    "bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)] hover:bg-[#fee2e2] dark:hover:bg-[#7f1d1d]/60 border-[var(--cf-danger-border)]",
  destructive:
    "bg-[var(--cf-danger)] text-white hover:bg-[var(--cf-danger-hover)] border-transparent shadow-xs",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-8 px-3 text-xs gap-1.5",
  md: "h-9 px-3.5 text-sm gap-2",
  lg: "h-10 px-4 text-sm gap-2",
  icon: "h-9 w-9 p-0",
};

export function Button({
  variant = "outline",
  size = "md",
  isLoading = false,
  disabled = false,
  className = "",
  type = "button",
  onClick,
  ref,
  children,
  ...props
}: ButtonProps) {
  const isDisabled = disabled || isLoading;

  return (
    <button
      ref={ref}
      type={type}
      disabled={isDisabled}
      aria-busy={isLoading || undefined}
      onClick={(event) => {
        if (isDisabled) {
          event.preventDefault();
          return;
        }
        onClick?.(event);
      }}
      className={`inline-flex items-center justify-center rounded-[var(--cf-radius-md)] border font-medium transition-colors duration-150 cursor-pointer disabled:cursor-not-allowed disabled:opacity-50 ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
      {...props}
    >
      {isLoading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}
