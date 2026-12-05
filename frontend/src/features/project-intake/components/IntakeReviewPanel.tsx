import { ArrowLeft, CheckCircle2, Info, RefreshCw } from "lucide-react";
import { useState } from "react";
import { getCategoryLabel } from "../../../config/categories";
import { Badge } from "../../../shared/components/Badge";
import { Button } from "../../../shared/components/Button";
import { Card } from "../../../shared/components/Card";
import { StatusBadge } from "../../../shared/components/StatusBadge";
import {
  formatConfirmationState,
  formatEvidenceOrigin,
  formatSourceType,
  formatWorkflowStatus,
} from "../../../shared/utils/formatters";
import type { IntakeValidationResponse } from "../../../types/contracts";
import { prepareAnalysisPayload } from "../serialization";
import type { ProjectIntakeDraft } from "../types";
import { validateIntakeDraft } from "../validation";

interface IntakeReviewPanelProps {
  draft: ProjectIntakeDraft;
  isSubmitting: boolean;
  intakeResult: IntakeValidationResponse | null;
  onReturnToEdit: () => void;
  onRefreshFromBackend: () => Promise<void>;
  onCompleteIntake: () => Promise<void>;
}

export function IntakeReviewPanel({
  draft,
  isSubmitting,
  intakeResult,
  onReturnToEdit,
  onRefreshFromBackend,
  onCompleteIntake,
}: IntakeReviewPanelProps) {
  const [showPayload, setShowPayload] = useState(false);

  const validation = validateIntakeDraft(draft);
  const writtenCount = draft.sources.filter((s) => s.channel_kind === "written").length;
  const meetingCount = draft.sources.filter((s) => s.channel_kind === "meeting").length;
  const payload = validation.isValid ? prepareAnalysisPayload(draft) : null;

  return (
    <div className="space-y-6">
      <Card
        title="Review Project Information"
        subtitle="Verify saved project details, source provenance, and wording before running Engine 1 requirement extraction."
      >
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {draft.workflowStatus === "ready_for_analysis" ? (
                <Badge tone="success">
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Intake Completed · Ready for Requirement Extraction</span>
                </Badge>
              ) : validation.isValid ? (
                <Badge tone="success">
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Validation Passed · Ready to Complete Intake</span>
                </Badge>
              ) : (
                <Badge tone="error">Incomplete Draft · Needs Required Fields</Badge>
              )}

              <Badge tone={draft.isBackendSynced ? "success" : "warning"}>
                {draft.isBackendSynced
                  ? `Saved in Backend (${draft.project_id})`
                  : "Unsaved Local Draft"}
              </Badge>
            </div>

            {draft.isBackendSynced && (
              <Button
                variant="outline"
                size="sm"
                isLoading={isSubmitting}
                onClick={() => void onRefreshFromBackend()}
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Refresh from Backend</span>
              </Button>
            )}
          </div>

          <dl className="grid gap-4 rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 p-4 sm:grid-cols-2">
            <div>
              <dt className="text-xs font-medium text-[var(--cf-text-muted)]">Project Title</dt>
              <dd className="mt-0.5 break-words text-sm font-semibold text-[var(--cf-text-primary)]">
                {draft.metadata.title.trim() || "Not provided"}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-medium text-[var(--cf-text-muted)]">Category</dt>
              <dd className="mt-0.5 text-sm text-[var(--cf-text-primary)]">
                {getCategoryLabel(draft.metadata.category)}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-xs font-medium text-[var(--cf-text-muted)]">
                Freelancer Description
              </dt>
              <dd className="mt-0.5 whitespace-pre-wrap break-words text-sm text-[var(--cf-text-secondary)]">
                {draft.metadata.description.trim() || "No description entered."}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-medium text-[var(--cf-text-muted)]">Total Sources</dt>
              <dd className="mt-0.5 text-sm font-semibold text-[var(--cf-text-primary)]">
                {draft.sources.length} ({writtenCount} written, {meetingCount} call/meeting notes)
              </dd>
            </div>
            <div>
              <dt className="text-xs font-medium text-[var(--cf-text-muted)]">Workflow Status</dt>
              <dd className="mt-0.5 text-sm font-medium text-[var(--cf-text-primary)]">
                {formatWorkflowStatus(draft.workflowStatus)}
              </dd>
            </div>
          </dl>

          {!validation.isValid && (
            <div
              role="alert"
              className="rounded-[var(--cf-radius-md)] border border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] p-4 text-sm text-[var(--cf-danger-text)] space-y-2"
            >
              <p className="font-semibold">Complete the following before finishing intake:</p>
              <ul className="list-disc pl-5 space-y-1 text-xs">
                {Object.values(validation.projectErrors)
                  .filter(Boolean)
                  .map((err) => (
                    <li key={err}>{err}</li>
                  ))}
                {validation.sourceIssues.map((issue) => (
                  <li key={issue}>{issue}</li>
                ))}
              </ul>
            </div>
          )}

          {draft.sources.length > 0 && (
            <div className="space-y-3">
              <h3 className="text-sm font-semibold text-[var(--cf-text-primary)]">
                Captured Sources &amp; Provenance
              </h3>
              {draft.sources.map((src) => (
                <div
                  key={src.source_id}
                  className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] p-3.5 space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold">{src.source_id}</span>
                      <Badge tone={src.channel_kind === "written" ? "neutral" : "warning"}>
                        {formatSourceType(src.source_type)}
                      </Badge>
                      <StatusBadge status="pending_review" />
                    </div>
                    <span className="text-xs text-[var(--cf-text-muted)]">
                      {formatEvidenceOrigin(src.evidence_origin)} ·{" "}
                      {formatConfirmationState(src.client_confirmation)}
                      {src.source_date ? ` · Date: ${src.source_date}` : ""}
                    </span>
                  </div>
                  {src.title && (
                    <p className="text-xs font-semibold text-[var(--cf-text-primary)]">
                      {src.title}
                    </p>
                  )}
                  <p className="whitespace-pre-wrap break-words [overflow-wrap:anywhere] text-sm text-[var(--cf-text-secondary)]">
                    {src.content}
                  </p>
                </div>
              ))}
            </div>
          )}

          <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] p-4 text-xs text-[var(--cf-info-text)] flex items-start gap-2.5">
            <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <div className="space-y-1">
              <p className="font-semibold">
                {intakeResult?.message ??
                  (validation.isValid
                    ? "Project information is ready for Engine 1 Requirement Extraction."
                    : "Add required project details and at least one source to prepare this draft for extraction.")}
              </p>
              <p>
                Completing intake validates project and source data on the backend without running
                AI extraction or implying client approval.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
            <Button variant="outline" disabled={isSubmitting} onClick={onReturnToEdit}>
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              <span>Return to Editing</span>
            </Button>

            <div className="flex flex-wrap items-center gap-2">
              {payload && (
                <Button variant="outline" size="sm" onClick={() => setShowPayload((prev) => !prev)}>
                  {showPayload ? "Hide Payload Preview" : "Developer Payload Preview"}
                </Button>
              )}
              <Button
                variant="primary"
                isLoading={isSubmitting}
                disabled={!validation.isValid}
                onClick={() => void onCompleteIntake()}
              >
                Complete Intake Validation
              </Button>
            </div>
          </div>

          {showPayload && payload && (
            <pre className="max-h-80 overflow-auto rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)] p-3 text-xs text-[var(--cf-text-primary)]">
              {JSON.stringify(payload, null, 2)}
            </pre>
          )}
        </div>
      </Card>
    </div>
  );
}
