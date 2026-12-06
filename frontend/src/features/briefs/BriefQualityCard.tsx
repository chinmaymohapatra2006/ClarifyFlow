import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  FileSearch,
  Info,
  ShieldCheck,
} from "lucide-react";
import { Badge } from "../../shared/components/Badge";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import type { BriefQualityIssue, ProjectBrief } from "../../types/contracts";

export interface BriefQualityCardProps {
  brief: ProjectBrief;
  onAction: (issue: BriefQualityIssue) => void;
}

export function BriefQualityCard({ brief, onAction }: BriefQualityCardProps) {
  const report = brief.quality_report;
  const trace = brief.traceability_report;

  const summary = report?.summary ?? {
    supported_requirements_count:
      (brief.functional_requirements ?? []).length +
      (brief.non_functional_requirements ?? []).length,
    approved_deliverables_count: (brief.confirmed_deliverables ?? []).length,
    preliminary_deliverables_count: (brief.preliminary_deliverables ?? []).length,
    pending_decisions_count: (brief.unresolved_decisions ?? []).length,
    conflicts_count: (brief.conflicts ?? []).length,
    exclusions_count: (brief.explicit_exclusions ?? []).length,
    blocking_count: 0,
    warning_count: (brief.warnings ?? []).length,
    info_count: 0,
  };

  const issues: BriefQualityIssue[] = report?.issues ?? [];

  return (
    <Card className="space-y-3" aria-labelledby="brief-quality-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-[var(--cf-primary)]" aria-hidden="true" />
          <h3
            id="brief-quality-heading"
            className="text-sm font-semibold text-[var(--cf-text-primary)]"
          >
            Quality &amp; Readiness Diagnostics
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {summary.blocking_count > 0 ? (
            <Badge tone="error">{summary.blocking_count} blocking</Badge>
          ) : (
            <Badge tone="success">
              <CheckCircle2 className="mr-1 inline h-3 w-3" aria-hidden="true" />0 blocking
              structural issues
            </Badge>
          )}
          {summary.warning_count > 0 && (
            <Badge tone="warning">{summary.warning_count} warning(s)</Badge>
          )}
          {summary.info_count > 0 && <Badge tone="neutral">{summary.info_count} note(s)</Badge>}
        </div>
      </div>

      {/* Real factual counts only — never fabricated percentage scores */}
      <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3 lg:grid-cols-6">
        <div className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-2">
          <div className="text-[11px] text-[var(--cf-text-muted)]">Supported Scope</div>
          <div className="mt-0.5 text-sm font-semibold text-[var(--cf-text-primary)]">
            {summary.supported_requirements_count}
          </div>
        </div>
        <div className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-2">
          <div className="text-[11px] text-[var(--cf-text-muted)]">Client Approved</div>
          <div className="mt-0.5 text-sm font-semibold text-[var(--cf-text-primary)]">
            {summary.approved_deliverables_count}
          </div>
        </div>
        <div className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-2">
          <div className="text-[11px] text-[var(--cf-text-muted)]">Awaiting Approval</div>
          <div className="mt-0.5 text-sm font-semibold text-[var(--cf-text-primary)]">
            {summary.preliminary_deliverables_count}
          </div>
        </div>
        <div className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-2">
          <div className="text-[11px] text-[var(--cf-text-muted)]">Pending Decisions</div>
          <div className="mt-0.5 text-sm font-semibold text-[var(--cf-text-primary)]">
            {summary.pending_decisions_count}
          </div>
        </div>
        <div className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-2">
          <div className="text-[11px] text-[var(--cf-text-muted)]">Open Conflicts</div>
          <div className="mt-0.5 text-sm font-semibold text-[var(--cf-text-primary)]">
            {summary.conflicts_count}
          </div>
        </div>
        <div className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-2">
          <div className="text-[11px] text-[var(--cf-text-muted)]">Exclusions</div>
          <div className="mt-0.5 text-sm font-semibold text-[var(--cf-text-primary)]">
            {summary.exclusions_count}
          </div>
        </div>
      </div>

      {trace && (
        <div className="flex flex-wrap items-center gap-2 rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/20 px-3 py-1.5 text-xs text-[var(--cf-text-secondary)]">
          <FileSearch className="h-3.5 w-3.5 text-[var(--cf-primary)]" aria-hidden="true" />
          <span>
            Evidence Traceability: <strong>{trace.supported_claims}</strong> / {trace.total_claims}{" "}
            claims evidence-backed · {trace.pending_review_claims} pending client review
            {trace.stale_claims > 0 ? ` · ${trace.stale_claims} stale` : ""}
          </span>
        </div>
      )}

      {issues.length > 0 && (
        <ul className="space-y-2 text-xs">
          {issues.map((issue, idx) => {
            const isBlocking = issue.severity === "blocking";
            const isWarning = issue.severity === "warning";
            return (
              <li
                key={`${issue.code}-${idx}`}
                className={`flex flex-wrap items-center justify-between gap-2 rounded border px-3 py-2 ${
                  isBlocking
                    ? "border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)]/40 text-[var(--cf-danger-text)]"
                    : isWarning
                      ? "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)]/40 text-[var(--cf-warning-text)]"
                      : "border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 text-[var(--cf-text-secondary)]"
                }`}
              >
                <div className="flex items-start gap-2">
                  {isBlocking ? (
                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  ) : isWarning ? (
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  ) : (
                    <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  )}
                  <div>
                    <span className="font-semibold uppercase tracking-wide">
                      {issue.severity}:{" "}
                    </span>
                    <span>{issue.message}</span>
                  </div>
                </div>
                {issue.action_target && issue.action_label && (
                  <Button variant="outline" size="sm" onClick={() => onAction(issue)}>
                    {issue.action_label}
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
