import type { HTMLAttributes, ReactNode } from "react";

export interface CardProps extends HTMLAttributes<HTMLElement> {
  title?: string;
  subtitle?: string;
  interactive?: boolean;
  noPadding?: boolean;
  children: ReactNode;
}

export function Card({
  title,
  subtitle,
  interactive = false,
  noPadding = false,
  children,
  className = "",
  ...props
}: CardProps) {
  return (
    <section
      className={`rounded-[var(--cf-radius-lg)] border border-[var(--cf-border)] bg-[var(--cf-surface)] ${
        noPadding ? "" : "p-5 sm:p-6"
      } shadow-[var(--cf-shadow-xs)] ${
        interactive
          ? "transition-colors duration-150 hover:border-[var(--cf-border-strong)] hover:bg-[var(--cf-surface-hover)]"
          : ""
      } ${className}`}
      {...props}
    >
      {(title || subtitle) && (
        <CardHeader className="mb-4">
          {title && <CardTitle>{title}</CardTitle>}
          {subtitle && <CardDescription>{subtitle}</CardDescription>}
        </CardHeader>
      )}
      {children}
    </section>
  );
}

export function CardHeader({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <header className={`space-y-1 ${className}`}>{children}</header>;
}

export function CardTitle({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <h2 className={`text-base sm:text-lg font-semibold text-[var(--cf-text-primary)] ${className}`}>
      {children}
    </h2>
  );
}

export function CardDescription({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <p className={`text-sm text-[var(--cf-text-secondary)] ${className}`}>{children}</p>;
}

export function CardContent({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <div className={className}>{children}</div>;
}

export function CardFooter({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <footer
      className={`mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-[var(--cf-border)] pt-4 ${className}`}
    >
      {children}
    </footer>
  );
}
