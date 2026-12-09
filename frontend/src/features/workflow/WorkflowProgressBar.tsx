import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Circle,
  Loader2,
  Lock,
  PlayCircle,
  RefreshCw,
} from "lucide-react";
import { Badge } from "../../shared/components/Badge";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import type {
  WorkflowNextAction,
  WorkflowStageId,
  WorkflowStageState,
  WorkflowStageStatus,
  WorkflowStatusResponse,
  WorkspaceTabId,
} from "../../types/contracts";

export interface WorkflowProgressBarProps {
  workflow: WorkflowStatusResponse | null;
  isLoading: boolean;
  isRunningStep: boolean;
  error: string | null;
  activeTab: WorkspaceTabId;
  onSelectTab: (tab: WorkspaceTabId) => void;
  onExecuteAction: (action: WorkflowNextAction) => Promise<void> | void;
  onRetryWorkflowStatus: () => void;
}

const STAGE_TO_TAB: Record<WorkflowStageId, WorkspaceTabId> = {
  intake: "capture",
  extraction: "extract",
  analysis: "ambiguity",
  clarification_generation: "clarifications",
  clarification_responses: "clarifications",
  brief_generation: "brief",
  brief_review: "brief",
};

function statusLabel(status: WorkflowStageStatus): string {
  switch (status) {
    case "completed":
      return "Completed";
    case "ready":
      return "Ready";
    case "running":
      return "Running";
    case "failed":
      return "Failed";
    case "stale":
      return "Stale";
    case "blocked":
      return "Blocked";
    default:
      return "Not Started";
  }
}

function statusTextClass(status: WorkflowStageStatus): string {
  switch (status) {
    case "completed":
      return "text-[var(--cf-success-text)]";
    case "failed":
      return "text-[var(--cf-danger-text)]";
    case "stale":
      return "text-[var(--cf-warning-text)]";
    case "ready":
    case "running":
      return "text-[var(--cf-primary)]";
    default:
      return "text-[var(--cf-text-secondary)]";
  }
}

function StageStatusIcon({ status }: { status: WorkflowStageStatus }) {
  switch (status) {
    case "completed":
      return (
        <CheckCircle2
          className="h-3.5 w-3.5 shrink-0 text-[var(--cf-success-text)]"
          aria-hidden="true"
        />
      );
    case "running":
      return (
        <Loader2
          className="h-3.5 w-3.5 shrink-0 animate-spin text-[var(--cf-primary)]"
          aria-hidden="true"
        />
      );
    case "failed":
      return (
        <AlertCircle
          className="h-3.5 w-3.5 shrink-0 text-[var(--cf-danger-text)]"
          aria-hidden="true"
        />
      );
    case "stale":
      return (
        <AlertTriangle
          className="h-3.5 w-3.5 shrink-0 text-[var(--cf-warning-text)]"
          aria-hidden="true"
        />
      );
    case "ready":
      return (
        <PlayCircle className="h-3.5 w-3.5 shrink-0 text-[var(--cf-primary)]" aria-hidden="true" />
      );
    case "blocked":
      return (
        <Lock className="h-3.5 w-3.5 shrink-0 text-[var(--cf-text-muted)]" aria-hidden="true" />
      );
    default:
      return (
        <Circle className="h-3.5 w-3.5 shrink-0 text-[var(--cf-text-muted)]" aria-hidden="true" />
      );
  }
}

export function WorkflowProgressBar({
  workflow,
  isLoading,
  isRunningStep,
  error,
  activeTab,
  onSelectTab,
  onExecuteAction,
  onRetryWorkflowStatus,
}: WorkflowProgressBarProps) {
  if (!workflow && !isLoading && !error) {
    return null;
  }

  const failedStages = (workflow?.stages ?? []).filter((s) => s.status === "failed");
  const currentStageState: WorkflowStageState | undefined = (workflow?.stages ?? []).find(
    (s) => s.stage === workflow?.current_stage
  );
  const nextActions = workflow?.next_actions ?? [];
  const recommendedActions = nextActions.filter((a) => a.is_recommended);
  const otherActions = nextActions.filter((a) => !a.is_recommended);
  const displayActions =
    recommendedActions.length > 0 ? recommendedActions : otherActions.slice(0, 2);

  return (
    <Card className="space-y-4" aria-labelledby="workflow-orchestrator-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2
            id="workflow-orchestrator-heading"
            className="text-base font-semibold text-[var(--cf-text-primary)]"
          >
            Discovery &amp; Clarification Workflow
          </h2>
          {workflow && (
            <>
              <Badge tone="neutral">
                Approval: {(workflow.brief_approval_state ?? "not_approved").replace("_", " ")}
              </Badge>
              {workflow.zero_issues_outcome && <Badge tone="success">Zero Unresolved Issues</Badge>}
            </>
          )}
        </div>

        <Button
          variant="outline"
          size="sm"
          disabled={isLoading || isRunningStep}
          onClick={onRetryWorkflowStatus}
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>Sync Workflow</span>
        </Button>
      </div>

      {workflow && (currentStageState || displayActions.length > 0) && (
        <div className="flex flex-col gap-3 rounded-[var(--cf-radius-md)] border border-[var(--cf-primary)]/20 bg-[var(--cf-primary-subtle)]/55 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0 space-y-0.5 text-xs">
            {currentStageState && (
              <p className="font-semibold text-[var(--cf-primary)]">
                Current stage: {currentStageState.label} ({statusLabel(currentStageState.status)})
                {currentStageState.notes[0] ? ` — ${currentStageState.notes[0]}` : ""}
              </p>
            )}
            {displayActions.length > 0 && (
              <p className="text-[var(--cf-text-secondary)]">
                <span className="font-medium text-[var(--cf-text-primary)]">Contextual next: </span>
                {displayActions[0].description}
              </p>
            )}
          </div>
          {displayActions.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {displayActions.map((act) => (
                <Button
                  key={act.action_id}
                  variant={act.is_recommended ? "primary" : "outline"}
                  size="sm"
                  isLoading={isRunningStep && act.method === "POST"}
                  disabled={isRunningStep}
                  onClick={() => void onExecuteAction(act)}
                >
                  <span>{act.label}</span>
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              ))}
            </div>
          )}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] px-3 py-2 text-xs text-[var(--cf-danger-text)]"
        >
          <span>{error}</span>
          <Button variant="outline" size="sm" onClick={onRetryWorkflowStatus}>
            Refresh Status
          </Button>
        </div>
      )}

      {failedStages.map((fs) => (
        <div
          key={fs.stage}
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)]/40 px-3 py-2 text-xs text-[var(--cf-danger-text)]"
        >
          <div>
            <strong>{fs.label} failed:</strong>{" "}
            {fs.last_error_message || "Stage processing failed. Prior records remain preserved."}
          </div>
          {fs.next_actions[0] && (
            <Button
              variant="outline"
              size="sm"
              disabled={isRunningStep}
              onClick={() => void onExecuteAction(fs.next_actions[0])}
            >
              {fs.next_actions[0].label}
            </Button>
          )}
        </div>
      ))}

      {workflow && Array.isArray(workflow.stages) && workflow.stages.length > 0 && (
        <nav aria-label="Project Workflow Progress">
          <ol className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 md:grid-cols-4 xl:grid-cols-7">
            {workflow.stages.map((stage, index) => {
              const tabId = STAGE_TO_TAB[stage.stage];
              const isCurrent = stage.stage === workflow.current_stage;
              const isFocusedTab = activeTab === tabId;

              return (
                <li key={stage.stage}>
                  <button
                    type="button"
                    aria-current={isCurrent ? "step" : undefined}
                    aria-label={`${index + 1}. ${stage.label} — ${statusLabel(stage.status)}`}
                    onClick={() => onSelectTab(tabId)}
                    className={`flex h-full w-full flex-col justify-between gap-1.5 rounded-[var(--cf-radius-md)] border p-3 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--cf-primary)] ${
                      isCurrent
                        ? "border-[var(--cf-primary)]/45 bg-[var(--cf-primary-subtle)]/70"
                        : isFocusedTab
                          ? "border-[var(--cf-border-strong)] bg-[var(--cf-surface-muted)]/35"
                          : "border-[var(--cf-border)] bg-[var(--cf-surface)] hover:bg-[var(--cf-surface-muted)]/20"
                    }`}
                  >
                    <div className="space-y-1">
                      <div className="flex items-center justify-between gap-1">
                        <span
                          className={`text-[11px] font-semibold ${
                            isCurrent ? "text-[var(--cf-primary)]" : "text-[var(--cf-text-muted)]"
                          }`}
                        >
                          Step {index + 1}
                        </span>
                        {!isCurrent && <StageStatusIcon status={stage.status} />}
                      </div>
                      <div
                        className={`text-xs font-semibold ${
                          isCurrent ? "text-[var(--cf-primary)]" : "text-[var(--cf-text-primary)]"
                        }`}
                      >
                        {stage.label}
                      </div>
                    </div>
                    <div className="space-y-1">
                      <p
                        className={`text-[11px] font-semibold ${
                          isCurrent ? "text-[var(--cf-primary)]" : statusTextClass(stage.status)
                        }`}
                      >
                        {statusLabel(stage.status)}
                      </p>
                      {stage.status === "blocked" && stage.blocked_reasons[0] && (
                        <p className="line-clamp-2 text-[11px] leading-snug text-[var(--cf-text-muted)]">
                          {stage.blocked_reasons[0]}
                        </p>
                      )}
                      {stage.is_stale && (
                        <p className="text-[11px] text-[var(--cf-warning-text)]">
                          Outdated relative to latest changes.
                        </p>
                      )}
                    </div>
                  </button>
                </li>
              );
            })}
          </ol>
        </nav>
      )}
    </Card>
  );
}
