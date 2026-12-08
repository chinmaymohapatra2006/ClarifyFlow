import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileDiff,
  GitPullRequest,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge } from "../../shared/components/Badge";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import { EmptyState } from "../../shared/components/Feedback";
import {
  formatApprovalState,
  formatConfirmationState,
  formatDecisionOwner,
} from "../../shared/utils/formatters";
import type {
  AnswerCompleteness,
  ProposalChangeType,
  ProposalReviewRequest,
  ProposalReviewState,
  ReconciliationProposal,
  ReconciliationProposalsListResponse,
  ResponseInterpretation,
} from "../../types/contracts";

const COMPLETENESS_META: Record<
  AnswerCompleteness,
  { label: string; tone: "neutral" | "success" | "warning" | "error" }
> = {
  complete: { label: "Complete answer (review still required)", tone: "neutral" },
  partial: { label: "Partially answered", tone: "warning" },
  ambiguous: { label: "Ambiguous answer", tone: "warning" },
  conflicting: { label: "Conflicting answer", tone: "error" },
  deferred: { label: "Deferred by respondent", tone: "neutral" },
  unrelated: { label: "Unrelated response", tone: "error" },
};

const REVIEW_STATE_META: Record<
  ProposalReviewState,
  { label: string; tone: "neutral" | "success" | "warning" | "error" }
> = {
  pending_review: { label: "Pending review", tone: "warning" },
  accepted_for_draft: { label: "Accepted for working draft", tone: "neutral" },
  rejected: { label: "Rejected", tone: "error" },
  deferred_review: { label: "Deferred review", tone: "neutral" },
};

const CHANGE_TYPE_LABELS: Record<ProposalChangeType, string> = {
  clarify_requirement: "Clarify requirement",
  update_description: "Update description",
  resolve_missing_decision: "Resolve missing decision",
  narrow_ambiguity: "Narrow ambiguity",
  propose_scope_exclusion: "Propose scope exclusion",
  propose_scope_addition: "Propose scope addition",
  scope_revision: "Scope revision",
  preserve_deferred: "Preserve deferred state",
};

interface ReconciliationPanelProps {
  resetKey?: string | number;
  reconcileState: ReconciliationProposalsListResponse | null;
  reviewingIds: Record<string, boolean>;
  onReviewProposal: (proposalId: string, payload: ProposalReviewRequest) => Promise<unknown>;
  onNavigateToSources: () => void;
}

export function ReconciliationPanel({
  resetKey,
  reconcileState,
  reviewingIds,
  onReviewProposal,
  onNavigateToSources,
}: ReconciliationPanelProps) {
  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [errorsById, setErrorsById] = useState<Record<string, string | null>>({});
  const [successById, setSuccessById] = useState<Record<string, string | null>>({});
  const prevResetKeyRef = useRef<string | number | undefined>(resetKey);

  useEffect(() => {
    if (prevResetKeyRef.current !== resetKey) {
      prevResetKeyRef.current = resetKey;
      setNotesById({});
      setErrorsById({});
      setSuccessById({});
    }
  }, [resetKey]);

  if (!reconcileState) return null;

  const {
    proposals,
    working_draft_requirements: drafts,
    revision_history: revisions,
    interpretations,
  } = reconcileState;

  const hasContent = proposals.length > 0 || interpretations.length > 0 || revisions.length > 0;
  if (!hasContent) return null;

  const handleAction = async (
    prop: ReconciliationProposal,
    action: ProposalReviewRequest["action"]
  ) => {
    setErrorsById((prev) => ({ ...prev, [prop.proposal_id]: null }));
    setSuccessById((prev) => ({ ...prev, [prop.proposal_id]: null }));
    try {
      const reviewed = await onReviewProposal(prop.proposal_id, {
        action,
        expected_revision: prop.revision,
        review_note: notesById[prop.proposal_id]?.trim() || undefined,
      });
      if (reviewed === null) return;
      setSuccessById((prev) => ({
        ...prev,
        [prop.proposal_id]:
          action === "accept_for_draft"
            ? "Applied to working draft. Client approval still required separately."
            : action === "reject"
              ? "Proposal rejected. Requirements remain unchanged."
              : "Kept for later review.",
      }));
    } catch (err) {
      setErrorsById((prev) => ({
        ...prev,
        [prop.proposal_id]:
          err instanceof Error ? err.message : "Review action failed. Original data was preserved.",
      }));
    }
  };

  return (
    <div className="space-y-5 pt-2">
      {/* Answer Interpretations */}
      {interpretations.length > 0 && (
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold text-[var(--cf-text-primary)]">
                Answer Interpretations &amp; Remaining Uncertainties
              </h3>
              <p className="text-xs text-[var(--cf-text-secondary)]">
                Shows whether recorded answers address the question completely, partially,
                ambiguously, or introduce conflicts. No interpretation auto-approves scope.
              </p>
            </div>
            <Badge tone="neutral">{interpretations.length} question(s) interpreted</Badge>
          </div>

          <div className="space-y-3">
            {interpretations.map((interp: ResponseInterpretation) => {
              const compMeta = COMPLETENESS_META[interp.completeness];
              return (
                <div
                  key={interp.interpretation_id}
                  className="space-y-2 rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-3.5"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-[var(--cf-text-primary)]">
                      {interp.question_id}
                    </span>
                    <Badge tone={compMeta.tone}>{compMeta.label}</Badge>
                    <Badge tone="neutral">
                      Addresses question: {interp.addresses_question ? "Yes" : "No"}
                    </Badge>
                    <Badge tone="neutral">
                      Owner effect: {formatDecisionOwner(interp.decision_ownership_effect)}
                    </Badge>
                    <Badge tone="warning">Human review required</Badge>
                  </div>

                  {interp.interpreted_facts.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {interp.interpreted_facts.map((fact, idx) => (
                        <span
                          key={`${fact.field}-${idx}`}
                          className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface)] px-2 py-0.5 text-xs text-[var(--cf-text-primary)]"
                        >
                          <strong>{fact.field}:</strong> {fact.value}
                        </span>
                      ))}
                    </div>
                  )}

                  {interp.remaining_uncertainties.length > 0 && (
                    <div className="rounded border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] px-3 py-2 text-xs text-[var(--cf-warning-text)]">
                      <strong>Remaining uncertainty:</strong>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4">
                        {interp.remaining_uncertainties.map((u) => (
                          <li key={u}>{u}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {interp.detected_conflicts.length > 0 && (
                    <div className="rounded border border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] px-3 py-2 text-xs text-[var(--cf-danger-text)]">
                      <strong>Detected answer conflict:</strong>
                      {interp.detected_conflicts.map((c, idx) => (
                        <div key={idx} className="mt-1 space-y-0.5">
                          <p>
                            Existing: {c.existing_statement}{" "}
                            <ArrowRight className="inline h-3 w-3" /> New response:{" "}
                            {c.response_statement}
                          </p>
                          <p>{c.conflict_description}</p>
                        </div>
                      ))}
                    </div>
                  )}

                  {interp.follow_up_questions.length > 0 && (
                    <div className="text-xs text-[var(--cf-text-secondary)]">
                      <strong>Suggested follow-up question(s):</strong>{" "}
                      {interp.follow_up_questions.join(" | ")}
                    </div>
                  )}

                  {interp.cross_question_matches.length > 0 && (
                    <div className="text-xs text-[var(--cf-text-muted)]">
                      <strong>Also addresses:</strong>{" "}
                      {interp.cross_question_matches
                        .map((m) => `${m.target_question_id} (${m.summary})`)
                        .join("; ")}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </Card>
      )}

      {/* Reconciliation Proposals & Before/After Comparison */}
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <GitPullRequest className="h-4 w-4 text-[var(--cf-primary)]" aria-hidden="true" />
              <h3 className="text-base font-semibold text-[var(--cf-text-primary)]">
                Reconciliation Proposals (Before / After Review)
              </h3>
            </div>
            <p className="text-xs text-[var(--cf-text-secondary)]">
              Accepting a proposal updates only the working draft. Client approval remains separate.
            </p>
          </div>
          <Button variant="outline" size="sm" onClick={onNavigateToSources}>
            Inspect Original Sources
          </Button>
        </div>

        {reconcileState.is_stale && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-[var(--cf-radius-md)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-3 text-xs text-[var(--cf-warning-text)]"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>
              <strong>Stale proposals detected:</strong> Sources changed after reconciliation. Stale
              proposals cannot be applied to the working draft.
            </p>
          </div>
        )}

        {proposals.length === 0 ? (
          <EmptyState
            title="No requirement updates proposed yet"
            description="Complete or partial answers referencing requirements will appear here for human review."
          />
        ) : (
          <div className="space-y-4">
            {proposals.map((prop) => {
              const revMeta = REVIEW_STATE_META[prop.review_status];
              const isBusy = Boolean(reviewingIds[prop.proposal_id]);
              const isFinalized =
                prop.review_status === "accepted_for_draft" || prop.review_status === "rejected";
              const canAct = !prop.is_stale && !isFinalized && !isBusy;

              return (
                <article
                  key={prop.proposal_id}
                  aria-label={`Reconciliation proposal ${prop.proposal_id}`}
                  className="space-y-3 rounded-[var(--cf-radius-lg)] border border-[var(--cf-border)] bg-[var(--cf-surface)] p-4 shadow-[var(--cf-shadow-xs)]"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-[var(--cf-text-primary)]">
                      {prop.proposal_id}
                    </span>
                    <Badge tone="neutral">{CHANGE_TYPE_LABELS[prop.change_type]}</Badge>
                    <Badge tone={revMeta.tone}>{revMeta.label}</Badge>
                    <Badge tone="neutral">
                      Approval: {formatApprovalState(prop.approval_state)}
                    </Badge>
                    <Badge tone="neutral">
                      Confirmation: {formatConfirmationState(prop.client_confirmation)}
                    </Badge>
                    {prop.is_stale && <Badge tone="error">Stale</Badge>}
                  </div>

                  {/* Mobile-safe Side-by-Side Comparison */}
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 p-3">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-[var(--cf-text-muted)]">
                        Current Requirement Info
                      </p>
                      <p className="mt-1 text-xs text-[var(--cf-text-primary)]">
                        {prop.current_value}
                      </p>
                    </div>
                    <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-primary)]/40 bg-[var(--cf-primary-subtle)]/40 p-3">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-[var(--cf-primary)]">
                        Proposed Working Draft Update
                      </p>
                      <p className="mt-1 text-xs font-medium text-[var(--cf-text-primary)]">
                        {prop.proposed_value}
                      </p>
                    </div>
                  </div>

                  <div className="text-xs text-[var(--cf-text-secondary)]">
                    <strong>Reason:</strong> {prop.reason} ·{" "}
                    <span>Requirements: {prop.related_requirement_ids.join(", ")}</span> ·{" "}
                    <span>Source Response: {prop.response_id}</span>
                  </div>

                  {errorsById[prop.proposal_id] && (
                    <div
                      role="alert"
                      className="rounded border border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] px-3 py-2 text-xs text-[var(--cf-danger-text)]"
                    >
                      {errorsById[prop.proposal_id]}
                    </div>
                  )}

                  {successById[prop.proposal_id] && (
                    <div
                      role="status"
                      className="rounded border border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] px-3 py-2 text-xs text-[var(--cf-info-text)]"
                    >
                      {successById[prop.proposal_id]}
                    </div>
                  )}

                  {!isFinalized && (
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                      <input
                        type="text"
                        aria-label={`Review note for ${prop.proposal_id}`}
                        placeholder="Optional review note (draft review is not client approval)"
                        value={notesById[prop.proposal_id] ?? ""}
                        disabled={!canAct}
                        onChange={(e) =>
                          setNotesById((prev) => ({ ...prev, [prop.proposal_id]: e.target.value }))
                        }
                        className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-1.5 text-xs text-[var(--cf-text-primary)] sm:max-w-xs"
                      />
                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          variant="primary"
                          size="sm"
                          disabled={!canAct}
                          isLoading={isBusy}
                          onClick={() => void handleAction(prop, "accept_for_draft")}
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Accept for Working Draft</span>
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={!canAct}
                          isLoading={isBusy}
                          onClick={() => void handleAction(prop, "defer_review")}
                        >
                          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Defer Review</span>
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={!canAct}
                          isLoading={isBusy}
                          onClick={() => void handleAction(prop, "reject")}
                        >
                          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Reject</span>
                        </Button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </Card>

      {/* Working Drafts & Revision History */}
      {drafts.length > 0 && (
        <Card className="space-y-3">
          <div className="flex items-center gap-2">
            <FileDiff className="h-4 w-4 text-[var(--cf-text-muted)]" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-[var(--cf-text-primary)]">
              Working Draft Requirements ({drafts.length}) &amp; Applied Revisions (
              {revisions.length})
            </h3>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2">
            {drafts.map((req) => (
              <div
                key={req.requirement_id}
                className="space-y-1 rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span className="font-mono font-semibold text-[var(--cf-text-primary)]">
                    {req.requirement_id} · Rev {req.revision}
                  </span>
                  <Badge tone="warning">
                    <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                    <span>Approval: {formatApprovalState(req.approval_state)}</span>
                  </Badge>
                </div>
                <p className="font-semibold text-[var(--cf-text-primary)]">{req.title}</p>
                <p className="text-[var(--cf-text-secondary)]">
                  <strong>Draft:</strong> {req.draft_description}
                </p>
                {req.draft_description !== req.original_description && (
                  <p className="text-[var(--cf-text-muted)]">
                    <strong>Original preserved:</strong> {req.original_description}
                  </p>
                )}
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
