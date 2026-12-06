import {
  AlertTriangle,
  ArrowRight,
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
import { formatApprovalState } from "../../shared/utils/formatters";
import type { ExtractionCandidate, ExtractionRunResult } from "../../types/contracts";
import type { IntakeSourceRecord } from "../project-intake/types";
import { EvidenceListView } from "./EvidenceViewer";

type ScopeFilter = "all" | ExtractionCandidate["scope_type"];

interface ExtractionResultsPanelProps {
  isBackendSynced: boolean;
  sources: IntakeSourceRecord[];
  runResult: ExtractionRunResult | null;
  isProcessing: boolean;
  error: string | null;
  isStale: boolean;
  onRunExtraction: () => Promise<ExtractionRunResult | null>;
  onNavigateToSources: () => void;
  onNavigateToAmbiguity?: () => void;
}

const SCOPE_LABELS: Record<ExtractionCandidate["scope_type"], string> = {
  positive_requirement: "Positive requirement",
  explicit_exclusion: "Explicit exclusion",
  tentative_idea: "Tentative idea",
  developer_proposal: "Developer proposal",
};

const CATEGORY_LABELS: Record<ExtractionCandidate["extraction_category"], string> = {
  project_objective: "Project Objective",
  functional: "Functional",
  non_functional: "Non-Functional",
  deliverable: "Deliverable",
  platform: "Platform",
  technical_constraint: "Technical Constraint",
  integration: "Integration",
  timeline: "Timeline",
  responsibility: "Responsibility",
  budget: "Budget",
  exclusion: "Exclusion",
  tentative: "Tentative",
};

export function ExtractionResultsPanel({
  isBackendSynced,
  sources,
  runResult,
  isProcessing,
  error,
  isStale,
  onRunExtraction,
  onNavigateToSources,
  onNavigateToAmbiguity,
}: ExtractionResultsPanelProps) {
  const [expandedCandidateIds, setExpandedCandidateIds] = useState<Record<string, boolean>>({});
  const [scopeFilter, setScopeFilter] = useState<ScopeFilter>("all");

  const sourcesById = useMemo(() => new Map(sources.map((src) => [src.source_id, src])), [sources]);

  const filteredCandidates = useMemo(() => {
    if (!runResult) return [];
    if (scopeFilter === "all") return runResult.candidates;
    return runResult.candidates.filter((cand) => cand.scope_type === scopeFilter);
  }, [runResult, scopeFilter]);

  const canExtract = isBackendSynced && sources.length > 0 && !isProcessing;

  const toggleCandidate = (candidateId: string) => {
    setExpandedCandidateIds((prev) => ({ ...prev, [candidateId]: !prev[candidateId] }));
  };

  return (
    <div className="space-y-6">
      <Card
        title="Engine 1 — Requirement Extraction"
        subtitle="Extract candidate requirements backed by exact quotations from your saved project sources. Extracted items remain pending review and are not automatically approved."
      >
        <div className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-wrap items-center gap-2">
              {runResult && (
                <Badge tone={isStale ? "warning" : "success"}>
                  {isStale
                    ? "Results Stale — Sources Modified"
                    : `${runResult.candidates.length} Candidate${runResult.candidates.length === 1 ? "" : "s"} Extracted`}
                </Badge>
              )}
              {runResult && (
                <Badge tone="neutral">
                  {runResult.provider} · {runResult.model} ({runResult.prompt_version})
                </Badge>
              )}
              {runResult?.reused_in_flight && <Badge tone="neutral">Reused active run</Badge>}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" onClick={onNavigateToSources}>
                Back to Sources
              </Button>
              {runResult &&
                !isStale &&
                runResult.candidates.length > 0 &&
                onNavigateToAmbiguity && (
                  <Button variant="outline" size="sm" onClick={onNavigateToAmbiguity}>
                    <span>Proceed to Ambiguity Analysis</span>
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                )}
              <Button
                variant="primary"
                isLoading={isProcessing}
                disabled={!canExtract}
                onClick={() => void onRunExtraction()}
              >
                {runResult ? (
                  <>
                    <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    <span>{isProcessing ? "Extracting…" : "Re-run Extraction"}</span>
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4" aria-hidden="true" />
                    <span>{isProcessing ? "Extracting…" : "Extract Requirements"}</span>
                  </>
                )}
              </Button>
            </div>
          </div>

          {runResult?.source_revisions && Object.keys(runResult.source_revisions).length > 0 && (
            <p className="text-xs text-[var(--cf-text-muted)]">
              Snapshot revisions:{" "}
              {Object.entries(runResult.source_revisions)
                .map(([sid, rev]) => `${sid} (r${rev})`)
                .join(", ")}
            </p>
          )}

          {!isBackendSynced && (
            <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-3.5 text-xs text-[var(--cf-warning-text)]">
              Save your project draft to the backend first before running requirement extraction.
            </div>
          )}

          {isBackendSynced && sources.length === 0 && (
            <EmptyState
              title="Add at least one source first"
              description="Engine 1 extracts requirements only from saved written client requests or call/meeting notes."
              action={
                <Button variant="outline" size="sm" onClick={onNavigateToSources}>
                  Add Project Sources
                </Button>
              }
            />
          )}

          {isProcessing && (
            <div
              role="status"
              className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/50 p-4"
            >
              <LoadingIndicator label="Running Engine 1 extraction and verifying source evidence…" />
            </div>
          )}

          {error && (
            <ErrorState
              title="Requirement extraction failed"
              message={error}
              onRetry={() => void onRunExtraction()}
              retryLabel="Retry Extraction"
            />
          )}

          {isStale && runResult && (
            <div
              role="status"
              className="flex items-start gap-2.5 rounded-[var(--cf-radius-md)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-3.5 text-xs text-[var(--cf-warning-text)]"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">Extraction results are stale</p>
                <p>
                  Project sources changed after this extraction run. Re-run extraction to refresh
                  candidates and evidence.
                </p>
              </div>
            </div>
          )}
        </div>
      </Card>

      {runResult && (
        <div className="space-y-4">
          {runResult.rejected_candidates.length > 0 && (
            <Card title="Rejected Unsupported Candidates">
              <ul className="list-disc space-y-1 pl-5 text-xs text-[var(--cf-danger-text)]">
                {runResult.rejected_candidates.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </Card>
          )}

          {runResult.warnings.length > 0 && (
            <Card title="Extraction & Evidence Warnings">
              <ul className="list-disc space-y-1 pl-5 text-xs text-[var(--cf-warning-text)]">
                {runResult.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            </Card>
          )}

          {runResult.candidates.length === 0 ? (
            <Card>
              <EmptyState
                title="No explicit requirements extracted"
                description="No supported requirement candidates matched the current source records."
              />
            </Card>
          ) : (
            <div className="space-y-3">
              <div
                role="group"
                aria-label="Filter extracted candidates by scope type"
                className="flex flex-wrap items-center gap-1.5"
              >
                {(
                  [
                    { id: "all", label: `All (${runResult.candidates.length})` },
                    {
                      id: "positive_requirement",
                      label: `Requirements (${
                        runResult.candidates.filter((c) => c.scope_type === "positive_requirement")
                          .length
                      })`,
                    },
                    {
                      id: "tentative_idea",
                      label: `Tentative (${
                        runResult.candidates.filter((c) => c.scope_type === "tentative_idea").length
                      })`,
                    },
                    {
                      id: "explicit_exclusion",
                      label: `Exclusions (${
                        runResult.candidates.filter((c) => c.scope_type === "explicit_exclusion")
                          .length
                      })`,
                    },
                  ] as const
                ).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    aria-pressed={scopeFilter === item.id}
                    onClick={() => setScopeFilter(item.id)}
                    className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors cursor-pointer ${
                      scopeFilter === item.id
                        ? "border-[var(--cf-primary)] bg-[var(--cf-primary-subtle)] text-[var(--cf-primary)]"
                        : "border-[var(--cf-border)] bg-[var(--cf-surface)] text-[var(--cf-text-secondary)] hover:bg-[var(--cf-surface-muted)]"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>

              {filteredCandidates.length === 0 ? (
                <Card>
                  <EmptyState
                    title="No candidates in this scope category"
                    description="Select All or another scope filter to view extracted items."
                  />
                </Card>
              ) : (
                filteredCandidates.map((cand) => {
                  const isExpanded = Boolean(expandedCandidateIds[cand.candidate_id]);
                  const hasMeetingNote = cand.evidence.some(
                    (ev) => ev.evidence_origin === "freelancer_meeting_notes"
                  );
                  return (
                    <article
                      key={cand.candidate_id}
                      aria-label={`Candidate ${cand.candidate_id}`}
                      className="space-y-3 rounded-[var(--cf-radius-lg)] border border-[var(--cf-border)] bg-[var(--cf-surface)] p-4 shadow-[var(--cf-shadow-xs)] sm:p-5"
                    >
                      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                        <div className="min-w-0 space-y-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)] px-2 py-0.5 font-mono text-xs font-semibold">
                              {cand.candidate_id}
                            </span>
                            <Badge tone="neutral">
                              {CATEGORY_LABELS[cand.extraction_category]}
                            </Badge>
                            <Badge
                              tone={
                                cand.scope_type === "explicit_exclusion"
                                  ? "error"
                                  : cand.scope_type === "tentative_idea" ||
                                      cand.scope_type === "developer_proposal"
                                    ? "warning"
                                    : "neutral"
                              }
                            >
                              {SCOPE_LABELS[cand.scope_type]}
                            </Badge>
                            <StatusBadge status="pending_review" />
                            <Badge tone={hasMeetingNote ? "warning" : "neutral"}>
                              {hasMeetingNote ? "Meeting notes" : "Written source"}
                            </Badge>
                            {cand.is_potential_conflict && <StatusBadge status="conflict" />}
                            {cand.is_possible_duplicate && (
                              <Badge tone="warning">Possible duplicate</Badge>
                            )}
                            {(cand.needs_human_review ||
                              cand.validation_outcome === "needs_review") && (
                              <Badge tone="warning">
                                <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                                <span>Needs review</span>
                              </Badge>
                            )}
                          </div>

                          <h3 className="break-words text-base font-semibold text-[var(--cf-text-primary)]">
                            {cand.title}
                          </h3>
                          <p className="cf-prose-width break-words text-sm leading-relaxed text-[var(--cf-text-secondary)]">
                            {cand.description}
                          </p>

                          {cand.conflict_note && (
                            <p className="text-xs font-medium text-[var(--cf-danger-text)]">
                              Potential contradiction: {cand.conflict_note}
                            </p>
                          )}
                          {cand.duplicate_note && (
                            <p className="text-xs font-medium text-[var(--cf-warning-text)]">
                              Duplicate check: {cand.duplicate_note}
                            </p>
                          )}
                          {cand.validation_warnings.length > 0 && (
                            <ul className="list-disc space-y-0.5 pl-4 text-xs text-[var(--cf-warning-text)]">
                              {cand.validation_warnings.map((w) => (
                                <li key={w}>{w}</li>
                              ))}
                            </ul>
                          )}
                        </div>

                        <Button
                          variant="outline"
                          size="sm"
                          aria-expanded={isExpanded}
                          onClick={() => toggleCandidate(cand.candidate_id)}
                          className="shrink-0"
                        >
                          {isExpanded ? (
                            <>
                              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>Hide Evidence ({cand.evidence.length})</span>
                            </>
                          ) : (
                            <>
                              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>View Evidence ({cand.evidence.length})</span>
                            </>
                          )}
                        </Button>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--cf-border)] pt-2.5 text-xs text-[var(--cf-text-muted)]">
                        <span>
                          Extracted — Pending Review · Approval:{" "}
                          {formatApprovalState(cand.approval_state)}
                          {cand.related_candidate_ids && cand.related_candidate_ids.length > 0
                            ? ` · Related: ${cand.related_candidate_ids.join(", ")}`
                            : ""}
                        </span>
                        <span>
                          Stated by: {cand.stated_actor} · Evidence items: {cand.evidence.length}
                        </span>
                      </div>

                      {isExpanded && (
                        <EvidenceListView
                          itemId={cand.candidate_id}
                          evidence={cand.evidence}
                          sourcesById={sourcesById}
                          onOpenSources={onNavigateToSources}
                        />
                      )}
                    </article>
                  );
                })
              )}
            </div>
          )}

          <div className="flex items-start gap-2 rounded-[var(--cf-radius-md)] border border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] p-3.5 text-xs text-[var(--cf-info-text)]">
            <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>
              {runResult.storage_notice} Extracted candidates remain pending review until Engine 2
              (Ambiguity Detection) and client verification are completed.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
