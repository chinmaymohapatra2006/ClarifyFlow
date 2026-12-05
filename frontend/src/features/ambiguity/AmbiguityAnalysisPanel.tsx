import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  Info,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Badge } from "../../shared/components/Badge";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import { EmptyState, ErrorState, LoadingIndicator } from "../../shared/components/Feedback";
import { StatusBadge } from "../../shared/components/StatusBadge";
import { formatApprovalState, formatReviewStatus } from "../../shared/utils/formatters";
import type {
  AmbiguityAnalysisResult,
  ConflictIssue,
  ExtractionRunResult,
  MissingDecisionIssue,
  PriorityLevel,
  RequirementAssessment,
} from "../../types/contracts";
import { EvidenceListView } from "../extraction/EvidenceViewer";
import type { IntakeSourceRecord } from "../project-intake/types";

export type AmbiguityViewFilter = "all" | "confirmed" | "unclear" | "missing" | "conflicts";
export type PriorityFilter = "all" | PriorityLevel;

interface AmbiguityAnalysisPanelProps {
  isBackendSynced: boolean;
  sources: IntakeSourceRecord[];
  extractionResult: ExtractionRunResult | null;
  isExtractionStale: boolean;
  analysisResult: AmbiguityAnalysisResult | null;
  isProcessing: boolean;
  error: string | null;
  isStale: boolean;
  onRunAnalysis: () => Promise<AmbiguityAnalysisResult | null>;
  onNavigateToSources: () => void;
  onNavigateToExtraction: () => void;
  onNavigateToClarifications?: () => void;
}

const PRIORITY_LABELS: Record<PriorityLevel, { label: string; tone: "error" | "warning" | "neutral" }> = {
  blocking: { label: "Blocking", tone: "error" },
  important: { label: "Important", tone: "warning" },
  preference: { label: "Preference", tone: "neutral" },
};

const OWNER_LABELS: Record<MissingDecisionIssue["suggested_decision_owner"], string> = {
  client_decides: "Client decides",
  developer_proposes: "Developer proposes option",
  decision_deferred: "Deferred decision",
  unassigned: "Unassigned",
};

const ISSUE_TYPE_LABELS: Record<NonNullable<MissingDecisionIssue["missing_issue_type"]>, string> = {
  scope_decision: "Scope decision",
  implementation_choice: "Implementation choice",
  client_responsibility: "Client responsibility",
  technical_constraint: "Technical constraint",
  timeline_clarification: "Timeline clarification",
  acceptance_criteria: "Acceptance criteria",
  optional_preference: "Optional preference",
};

function AssessmentCard({
  item,
  sourcesById,
  isExpanded,
  onToggleExpand,
  onNavigateToSources,
}: {
  item: RequirementAssessment;
  sourcesById: Map<string, IntakeSourceRecord>;
  isExpanded: boolean;
  onToggleExpand: () => void;
  onNavigateToSources: () => void;
}) {
  const priMeta = PRIORITY_LABELS[item.priority];

  return (
    <article
      aria-label={`Assessment ${item.requirement_id}`}
      className="space-y-3 rounded-[var(--cf-radius-lg)] border border-[var(--cf-border)] bg-[var(--cf-surface)] p-4 shadow-[var(--cf-shadow-xs)] sm:p-5"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)] px-2 py-0.5 font-mono text-xs font-semibold">
              {item.requirement_id}
            </span>
            <StatusBadge status={item.classification} />
            <Badge tone={priMeta.tone}>{priMeta.label}</Badge>
            <StatusBadge status="pending_review" />
            <Badge tone="neutral">Approval: {formatApprovalState(item.approval_state)}</Badge>
            {item.is_explicit_exclusion && <Badge tone="error">Explicit exclusion</Badge>}
            {item.is_tentative && <Badge tone="warning">Tentative idea</Badge>}
            {item.has_conflict && <StatusBadge status="conflict" />}
            {item.requires_human_review && (
              <Badge tone="warning">
                <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                <span>Review required</span>
              </Badge>
            )}
          </div>

          <h3 className="break-words text-base font-semibold text-[var(--cf-text-primary)]">
            {item.title}
          </h3>
          <p className="cf-prose-width break-words text-sm leading-relaxed text-[var(--cf-text-secondary)]">
            {item.description}
          </p>
          <p className="text-xs text-[var(--cf-text-primary)]">
            <span className="font-semibold">Classification reason:</span> {item.reason}
          </p>
          {item.priority_reason && (
            <p className="text-xs text-[var(--cf-text-muted)]">
              <span className="font-semibold">Priority rationale:</span> {item.priority_reason}
            </p>
          )}

          {item.vague_terms.length > 0 && (
            <p className="text-xs text-[var(--cf-warning-text)]">
              Vague or unqualified terms: {item.vague_terms.join(", ")}
            </p>
          )}

          {item.ambiguity_notes.length > 0 && (
            <ul className="list-disc space-y-0.5 pl-4 text-xs text-[var(--cf-text-secondary)]">
              {item.ambiguity_notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}
        </div>

        <Button
          variant="outline"
          size="sm"
          aria-expanded={isExpanded}
          onClick={onToggleExpand}
          className="shrink-0"
        >
          {isExpanded ? (
            <>
              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Hide Evidence ({item.evidence.length})</span>
            </>
          ) : (
            <>
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
              <span>View Evidence ({item.evidence.length})</span>
            </>
          )}
        </Button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--cf-border)] pt-2.5 text-xs text-[var(--cf-text-muted)]">
        <span>
          Review: {formatReviewStatus(item.review_status)} · Approval:{" "}
          {formatApprovalState(item.approval_state)}
          {item.related_conflict_ids.length > 0
            ? ` · Conflicts: ${item.related_conflict_ids.join(", ")}`
            : ""}
        </span>
        <span>
          Sources: {item.source_ids.join(", ") || "None"} · Stated by: {item.stated_actor}
        </span>
      </div>

      {isExpanded && (
        <EvidenceListView
          itemId={item.requirement_id}
          evidence={item.evidence}
          sourcesById={sourcesById}
          onOpenSources={onNavigateToSources}
        />
      )}
    </article>
  );
}

function MissingDecisionCard({ issue }: { issue: MissingDecisionIssue }) {
  const priMeta = PRIORITY_LABELS[issue.priority];

  return (
    <article
      aria-label={`Missing decision ${issue.issue_id}`}
      className="space-y-2.5 rounded-[var(--cf-radius-lg)] border border-[var(--cf-border)] bg-[var(--cf-surface)] p-4 shadow-[var(--cf-shadow-xs)] sm:p-5"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)] px-2 py-0.5 font-mono text-xs font-semibold">
          {issue.issue_id}
        </span>
        <StatusBadge status="missing" />
        <Badge tone={priMeta.tone}>{priMeta.label}</Badge>
        {issue.missing_issue_type && (
          <Badge tone="neutral">{ISSUE_TYPE_LABELS[issue.missing_issue_type]}</Badge>
        )}
        {issue.is_conditional && <Badge tone="warning">Conditional</Badge>}
        <Badge tone="neutral">{OWNER_LABELS[issue.suggested_decision_owner]}</Badge>
        <Badge tone="neutral">Approval: {formatApprovalState(issue.approval_state)}</Badge>
        {issue.developer_can_recommend && (
          <Badge tone="neutral">Developer option allowed</Badge>
        )}
      </div>

      <h3 className="break-words text-base font-semibold text-[var(--cf-text-primary)]">
        {issue.title}
      </h3>
      <p className="cf-prose-width break-words text-sm leading-relaxed text-[var(--cf-text-secondary)]">
        {issue.reason}
      </p>
      <p className="text-xs text-[var(--cf-text-muted)]">
        <span className="font-semibold">Priority rationale:</span> {issue.priority_reason}
      </p>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--cf-border)] pt-2 text-xs text-[var(--cf-text-muted)]">
        <span>Triggered by: {issue.related_requirement_ids.join(", ")}</span>
        <span>
          No fabricated client quote (analysis-discovered gap) ·{" "}
          {issue.workflow_status.replace(/_/g, " ")}
        </span>
      </div>
    </article>
  );
}

function ConflictCard({
  conflict,
  onNavigateToSources,
}: {
  conflict: ConflictIssue;
  onNavigateToSources: () => void;
}) {
  const priMeta = PRIORITY_LABELS[conflict.priority];

  return (
    <article
      aria-label={`Conflict ${conflict.conflict_id}`}
      className="space-y-2.5 rounded-[var(--cf-radius-lg)] border border-[var(--cf-danger-border)] bg-[var(--cf-surface)] p-4 shadow-[var(--cf-shadow-xs)] sm:p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)] px-2 py-0.5 font-mono text-xs font-semibold">
            {conflict.conflict_id}
          </span>
          <StatusBadge status="conflict" />
          <Badge tone={priMeta.tone}>{priMeta.label}</Badge>
          <Badge tone="neutral">{conflict.conflict_type.replace(/_/g, " ")}</Badge>
          {conflict.conflict_status && (
            <Badge
              tone={conflict.conflict_status === "definite_contradiction" ? "error" : "warning"}
            >
              {conflict.conflict_status === "definite_contradiction"
                ? "Definite contradiction"
                : "Potential contradiction"}
            </Badge>
          )}
          {conflict.conflicting_dimension && (
            <Badge tone="neutral">Dimension: {conflict.conflicting_dimension}</Badge>
          )}
          {conflict.is_possible_revision && (
            <Badge tone="warning">Possible scope revision</Badge>
          )}
        </div>
        <Button variant="outline" size="sm" onClick={onNavigateToSources}>
          Inspect Sources
        </Button>
      </div>

      <h3 className="text-base font-semibold text-[var(--cf-text-primary)]">{conflict.title}</h3>
      <p className="text-sm text-[var(--cf-text-secondary)]">{conflict.description}</p>

      {conflict.statements.length > 0 && (
        <ul className="list-disc space-y-1 rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 p-3 pl-7 text-xs text-[var(--cf-text-primary)]">
          {conflict.statements.map((stmt) => (
            <li key={stmt}>{stmt}</li>
          ))}
        </ul>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--cf-text-muted)]">
        <span>
          Requirements: {conflict.related_requirement_ids.join(", ")} · Sources:{" "}
          {conflict.source_ids.join(", ")}
        </span>
        <span>Human review required — neither statement auto-selected</span>
      </div>
    </article>
  );
}

export function AmbiguityAnalysisPanel({
  isBackendSynced,
  sources,
  extractionResult,
  isExtractionStale,
  analysisResult,
  isProcessing,
  error,
  isStale,
  onRunAnalysis,
  onNavigateToSources,
  onNavigateToExtraction,
  onNavigateToClarifications,
}: AmbiguityAnalysisPanelProps) {
  const [viewFilter, setViewFilter] = useState<AmbiguityViewFilter>("all");
  const [priorityFilter, setPriorityFilter] = useState<PriorityFilter>("all");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const sourcesById = useMemo(
    () => new Map(sources.map((src) => [src.source_id, src])),
    [sources]
  );

  const hasCurrentExtraction = Boolean(
    isBackendSynced &&
      extractionResult &&
      !isExtractionStale &&
      extractionResult.candidates.length > 0
  );

  const canAnalyze = hasCurrentExtraction && !isProcessing;

  const toggleExpand = (reqId: string) => {
    setExpandedIds((prev) => ({ ...prev, [reqId]: !prev[reqId] }));
  };

  const filteredAssessments = useMemo(() => {
    if (!analysisResult) return [];
    return analysisResult.assessments.filter((a) => {
      if (viewFilter === "confirmed" && a.classification !== "confirmed") return false;
      if (viewFilter === "unclear" && a.classification !== "unclear") return false;
      if (viewFilter === "missing" || viewFilter === "conflicts") return false;
      if (priorityFilter !== "all" && a.priority !== priorityFilter) return false;
      return true;
    });
  }, [analysisResult, viewFilter, priorityFilter]);

  const filteredMissing = useMemo(() => {
    if (!analysisResult) return [];
    if (viewFilter !== "all" && viewFilter !== "missing") return [];
    return analysisResult.missing_decisions.filter(
      (m) => priorityFilter === "all" || m.priority === priorityFilter
    );
  }, [analysisResult, viewFilter, priorityFilter]);

  const filteredConflicts = useMemo(() => {
    if (!analysisResult) return [];
    if (viewFilter !== "all" && viewFilter !== "conflicts") return [];
    return analysisResult.conflicts.filter(
      (c) => priorityFilter === "all" || c.priority === priorityFilter
    );
  }, [analysisResult, viewFilter, priorityFilter]);

  return (
    <div className="space-y-6">
      <Card
        title="Engine 2 — Ambiguity & Missing-Information Analysis"
        subtitle="Classify extracted requirements as Confirmed or Unclear, identify missing project decisions, flag source contradictions, and prioritize unresolved issues. Clear classifications are not automatic client approvals."
      >
        <div className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-wrap items-center gap-2">
              {analysisResult && (
                <Badge tone={isStale ? "warning" : "success"}>
                  {isStale
                    ? "Analysis Stale — Re-run Required"
                    : `${analysisResult.summary.total_requirements} Assessed · ${analysisResult.summary.missing_count} Missing · ${analysisResult.summary.conflict_count} Conflicts`}
                </Badge>
              )}
              {analysisResult && (
                <Badge tone="neutral">
                  {analysisResult.provider} · {analysisResult.model} ({analysisResult.prompt_version})
                </Badge>
              )}
              {analysisResult?.reused_in_flight && (
                <Badge tone="neutral">Reused active run</Badge>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" onClick={onNavigateToExtraction}>
                Back to Extraction
              </Button>
              {analysisResult && !isStale && onNavigateToClarifications && (
                <Button variant="primary" size="sm" onClick={onNavigateToClarifications}>
                  Proceed to Clarifications
                </Button>
              )}
              <Button
                variant="primary"
                isLoading={isProcessing}
                disabled={!canAnalyze}
                onClick={() => void onRunAnalysis()}
              >
                {analysisResult ? (
                  <>
                    <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    <span>{isProcessing ? "Analyzing…" : "Re-run Analysis"}</span>
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4" aria-hidden="true" />
                    <span>{isProcessing ? "Analyzing…" : "Analyze Requirements"}</span>
                  </>
                )}
              </Button>
            </div>
          </div>

          {!isBackendSynced && (
            <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-3.5 text-xs text-[var(--cf-warning-text)]">
              Save your project draft to the backend and run Engine 1 requirement extraction first.
            </div>
          )}

          {isBackendSynced && !extractionResult && (
            <EmptyState
              title="Run Engine 1 requirement extraction first"
              description="Engine 2 analyzes validated extracted requirement candidates rather than raw unparsed text."
              action={
                <Button variant="outline" size="sm" onClick={onNavigateToExtraction}>
                  Go to Extract Requirements
                </Button>
              }
            />
          )}

          {isBackendSynced && extractionResult && isExtractionStale && (
            <div
              role="status"
              className="flex flex-col gap-2 rounded-[var(--cf-radius-md)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-3.5 text-xs text-[var(--cf-warning-text)] sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <p>
                  Extracted requirements are stale because project sources changed. Re-run Engine 1
                  extraction before running ambiguity analysis.
                </p>
              </div>
              <Button variant="outline" size="sm" onClick={onNavigateToExtraction}>
                Re-run Extraction
              </Button>
            </div>
          )}

          {isProcessing && (
            <div
              role="status"
              className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/50 p-4"
            >
              <LoadingIndicator label="Running Engine 2 ambiguity, checklist, and conflict analysis…" />
            </div>
          )}

          {error && (
            <ErrorState
              title="Ambiguity analysis failed"
              message={error}
              onRetry={() => void onRunAnalysis()}
              retryLabel="Retry Analysis"
            />
          )}

          {isStale && analysisResult && !isExtractionStale && (
            <div
              role="status"
              className="flex items-start gap-2.5 rounded-[var(--cf-radius-md)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-3.5 text-xs text-[var(--cf-warning-text)]"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">Ambiguity analysis results are stale</p>
                <p>
                  Sources or extraction runs changed since this analysis. Re-run analysis to refresh
                  classifications and issues.
                </p>
              </div>
            </div>
          )}
        </div>
      </Card>

      {analysisResult && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <button
              type="button"
              onClick={() =>
                setViewFilter((prev) => (prev === "confirmed" ? "all" : "confirmed"))
              }
              aria-pressed={viewFilter === "confirmed"}
              className={`rounded-[var(--cf-radius-md)] border p-3 text-left transition-colors cursor-pointer ${
                viewFilter === "confirmed"
                  ? "border-[var(--cf-primary)] bg-[var(--cf-primary-subtle)]/40"
                  : "border-[var(--cf-border)] bg-[var(--cf-surface)] hover:bg-[var(--cf-surface-hover)]"
              }`}
            >
              <p className="text-xs font-medium text-[var(--cf-text-muted)]">
                Confirmed (In Sources)
              </p>
              <p className="mt-0.5 text-xl font-semibold text-[var(--cf-info-text)]">
                {analysisResult.summary.confirmed_count}
              </p>
              <p className="mt-0.5 text-[11px] text-[var(--cf-text-muted)]">
                Clear wording; still unapproved
              </p>
            </button>
            <button
              type="button"
              onClick={() => setViewFilter((prev) => (prev === "unclear" ? "all" : "unclear"))}
              aria-pressed={viewFilter === "unclear"}
              className={`rounded-[var(--cf-radius-md)] border p-3 text-left transition-colors cursor-pointer ${
                viewFilter === "unclear"
                  ? "border-[var(--cf-primary)] bg-[var(--cf-primary-subtle)]/40"
                  : "border-[var(--cf-border)] bg-[var(--cf-surface)] hover:bg-[var(--cf-surface-hover)]"
              }`}
            >
              <p className="text-xs font-medium text-[var(--cf-text-muted)]">Unclear</p>
              <p className="mt-0.5 text-xl font-semibold text-[var(--cf-warning-text)]">
                {analysisResult.summary.unclear_count}
              </p>
              <p className="mt-0.5 text-[11px] text-[var(--cf-text-muted)]">
                Stated, but vague or incomplete
              </p>
            </button>
            <button
              type="button"
              onClick={() => setViewFilter((prev) => (prev === "missing" ? "all" : "missing"))}
              aria-pressed={viewFilter === "missing"}
              className={`rounded-[var(--cf-radius-md)] border p-3 text-left transition-colors cursor-pointer ${
                viewFilter === "missing"
                  ? "border-[var(--cf-primary)] bg-[var(--cf-primary-subtle)]/40"
                  : "border-[var(--cf-border)] bg-[var(--cf-surface)] hover:bg-[var(--cf-surface-hover)]"
              }`}
            >
              <p className="text-xs font-medium text-[var(--cf-text-muted)]">Missing Decisions</p>
              <p className="mt-0.5 text-xl font-semibold text-[var(--cf-text-primary)]">
                {analysisResult.summary.missing_count}
              </p>
              <p className="mt-0.5 text-[11px] text-[var(--cf-text-muted)]">
                Required choices not provided
              </p>
            </button>
            <button
              type="button"
              onClick={() =>
                setViewFilter((prev) => (prev === "conflicts" ? "all" : "conflicts"))
              }
              aria-pressed={viewFilter === "conflicts"}
              className={`rounded-[var(--cf-radius-md)] border p-3 text-left transition-colors cursor-pointer ${
                viewFilter === "conflicts"
                  ? "border-[var(--cf-primary)] bg-[var(--cf-primary-subtle)]/40"
                  : "border-[var(--cf-border)] bg-[var(--cf-surface)] hover:bg-[var(--cf-surface-hover)]"
              }`}
            >
              <p className="text-xs font-medium text-[var(--cf-text-muted)]">Conflicts</p>
              <p className="mt-0.5 text-xl font-semibold text-[var(--cf-danger-text)]">
                {analysisResult.summary.conflict_count}
              </p>
              <p className="mt-0.5 text-[11px] text-[var(--cf-text-muted)]">
                Contradictory source statements
              </p>
            </button>
          </div>

          <Card>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div
                role="tablist"
                aria-label="Filter analysis categories"
                className="flex flex-wrap items-center gap-1.5"
              >
                {(
                  [
                    {
                      id: "all",
                      label: `All (${
                        analysisResult.summary.total_requirements +
                        analysisResult.summary.missing_count +
                        analysisResult.summary.conflict_count
                      })`,
                    },
                    { id: "confirmed", label: `Confirmed (${analysisResult.summary.confirmed_count})` },
                    { id: "unclear", label: `Unclear (${analysisResult.summary.unclear_count})` },
                    { id: "missing", label: `Missing (${analysisResult.summary.missing_count})` },
                    { id: "conflicts", label: `Conflicts (${analysisResult.summary.conflict_count})` },
                  ] as const
                ).map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={viewFilter === tab.id}
                    onClick={() => setViewFilter(tab.id)}
                    className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--cf-focus-ring)] ${
                      viewFilter === tab.id
                        ? "border-[var(--cf-primary)] bg-[var(--cf-primary)]/10 text-[var(--cf-text-primary)]"
                        : "border-[var(--cf-border)] bg-[var(--cf-surface)] text-[var(--cf-text-muted)] hover:text-[var(--cf-text-primary)]"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              <div
                role="group"
                aria-label="Filter by priority"
                className="flex flex-wrap items-center gap-1.5"
              >
                {(["all", "blocking", "important", "preference"] as const).map((pri) => (
                  <button
                    key={pri}
                    type="button"
                    aria-pressed={priorityFilter === pri}
                    onClick={() => setPriorityFilter(pri)}
                    className={`rounded-[var(--cf-radius-md)] border px-2.5 py-1 text-xs font-medium capitalize transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--cf-focus-ring)] ${
                      priorityFilter === pri
                        ? "border-[var(--cf-primary)] bg-[var(--cf-primary)]/10 text-[var(--cf-text-primary)]"
                        : "border-[var(--cf-border)] bg-[var(--cf-surface)] text-[var(--cf-text-muted)] hover:text-[var(--cf-text-primary)]"
                    }`}
                  >
                    {pri === "all" ? "All priorities" : pri}
                  </button>
                ))}
              </div>
            </div>
          </Card>

          {analysisResult.rejected_issues.length > 0 && (
            <Card title="Filtered Unsupported Issues">
              <ul className="list-disc space-y-1 pl-5 text-xs text-[var(--cf-warning-text)]">
                {analysisResult.rejected_issues.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </Card>
          )}

          {analysisResult.warnings.length > 0 && (
            <Card title="Analysis Warnings">
              <ul className="list-disc space-y-1 pl-5 text-xs text-[var(--cf-warning-text)]">
                {analysisResult.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </Card>
          )}

          {(viewFilter === "all" || viewFilter === "conflicts") &&
            filteredConflicts.length > 0 && (
              <section aria-label="Conflicts section" className="space-y-3">
                <div>
                  <h3 className="text-sm font-semibold text-[var(--cf-text-primary)]">
                    Source Contradictions &amp; Conflicts ({filteredConflicts.length})
                  </h3>
                  <p className="text-xs text-[var(--cf-text-muted)]">
                    Statements across sources disagree; neither version is automatically chosen.
                  </p>
                </div>
                {filteredConflicts.map((conf) => (
                  <ConflictCard
                    key={conf.conflict_id}
                    conflict={conf}
                    onNavigateToSources={onNavigateToSources}
                  />
                ))}
              </section>
            )}

          {(viewFilter === "all" || viewFilter === "missing") && (
            <section aria-label="Missing decisions section" className="space-y-3">
              <div>
                <h3 className="text-sm font-semibold text-[var(--cf-text-primary)]">
                  Missing Decisions &amp; Clarification Topics ({filteredMissing.length})
                </h3>
                <p className="text-xs text-[var(--cf-text-muted)]">
                  Required project decisions not yet specified in any client source.
                </p>
              </div>
              {filteredMissing.length === 0 ? (
                <Card>
                  <EmptyState
                    title="No missing decisions detected for the active filter"
                    description="No missing decisions matched this filter in the current analysis. This does not mean the entire project is client-approved."
                  />
                </Card>
              ) : (
                filteredMissing.map((miss) => (
                  <MissingDecisionCard key={miss.issue_id} issue={miss} />
                ))
              )}
            </section>
          )}

          {(viewFilter === "all" ||
            viewFilter === "confirmed" ||
            viewFilter === "unclear") && (
            <section aria-label="Requirement assessments section" className="space-y-3">
              <div>
                <h3 className="text-sm font-semibold text-[var(--cf-text-primary)]">
                  Requirement Assessments ({filteredAssessments.length})
                </h3>
                <p className="text-xs text-[var(--cf-text-muted)]">
                  Confirmed requirements are clear in the sources (not yet client-approved);
                  Unclear requirements need sharper criteria or scope boundaries.
                </p>
              </div>
              {filteredAssessments.length === 0 ? (
                <Card>
                  <EmptyState
                    title="No requirement assessments match this filter"
                    description="Adjust classification or priority filters to view other items."
                  />
                </Card>
              ) : (
                filteredAssessments.map((item) => (
                  <AssessmentCard
                    key={item.requirement_id}
                    item={item}
                    sourcesById={sourcesById}
                    isExpanded={Boolean(expandedIds[item.requirement_id])}
                    onToggleExpand={() => toggleExpand(item.requirement_id)}
                    onNavigateToSources={onNavigateToSources}
                  />
                ))
              )}
            </section>
          )}

          <div className="flex items-start gap-2 rounded-[var(--cf-radius-md)] border border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] p-3.5 text-xs text-[var(--cf-info-text)]">
            <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>
              {analysisResult.storage_notice} Confirmed classifications reflect clarity in the
              saved sources only—they do not constitute client approval. Clarification questions and
              Decision Ownership workflows belong to Engine 3.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
