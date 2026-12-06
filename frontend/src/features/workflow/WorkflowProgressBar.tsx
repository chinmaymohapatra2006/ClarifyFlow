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

function statusBadgeTone(status: WorkflowStageStatus): "neutral" | "success" | "warning" | "error" {
  switch (status) {
    case "completed":
      return "success";
    case "failed":
      return "error";
    case "stale":
    case "ready":
    case "running":
      return "warning";
    default:
      return "neutral";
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
    <Card className="space-y-3" aria-labelledby="workflow-orchestrator-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2
              id="workflow-orchestrator-heading"
              className="text-sm font-semibold text-[var(--cf-text-primary)]"
            >
              Discovery &amp; Clarification Workflow
            </h2>
            {workflow && (
              <>
                <Badge tone="neutral">
                  Approval: {(workflow.brief_approval_state ?? "not_approved").replace("_", " ")}
                </Badge>
                {workflow.zero_issues_outcome && (
                  <Badge tone="success">Zero Unresolved Issues</Badge>
                )}
              </>
            )}
          </div>
          {currentStageState && (
            <p className="text-xs text-[var(--cf-text-secondary)]">
              Current stage: <strong>{currentStageState.label}</strong> (
              {statusLabel(currentStageState.status)})
              {currentStageState.notes[0] ? ` — ${currentStageState.notes[0]}` : ""}
            </p>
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
          <ol className="grid grid-cols-1 gap-2 sm:grid-cols-2 md:grid-cols-4 xl:grid-cols-7">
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
                    className={`flex h-full w-full flex-col justify-between gap-1.5 rounded-[var(--cf-radius-md)] border p-2.5 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--cf-primary)] ${
                      isCurrent
                        ? "border-[var(--cf-primary)] bg-[var(--cf-primary-subtle)]/40"
                        : isFocusedTab
                          ? "border-[var(--cf-text-secondary)] bg-[var(--cf-surface-muted)]/30"
                          : "border-[var(--cf-border)] bg-[var(--cf-surface)] hover:bg-[var(--cf-surface-muted)]/20"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-[11px] font-medium text-[var(--cf-text-muted)]">
                        Step {index + 1}
                      </span>
                      <StageStatusIcon status={stage.status} />
                    </div>
                    <div className="text-xs font-semibold text-[var(--cf-text-primary)]">
                      {stage.label}
                    </div>
                    <div className="flex flex-wrap items-center gap-1">
                      <Badge tone={statusBadgeTone(stage.status)}>
                        {statusLabel(stage.status)}
                      </Badge>
                    </div>
                    {stage.status === "blocked" && stage.blocked_reasons[0] && (
                      <p className="line-clamp-2 text-[11px] text-[var(--cf-text-muted)]">
                        {stage.blocked_reasons[0]}
                      </p>
                    )}
                    {stage.is_stale && (
                      <p className="text-[11px] text-[var(--cf-warning-text)]">
                        Outdated relative to latest changes.
                      </p>
                    )}
                  </button>
                </li>
              );
            })}
          </ol>
        </nav>
      )}

      {workflow && displayActions.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--cf-border)] pt-2.5 text-xs">
          <div className="text-[var(--cf-text-secondary)]">
            <span className="font-semibold text-[var(--cf-text-primary)]">Contextual next: </span>
            {displayActions[0].description}
          </div>
          <div className="flex flex-wrap items-center gap-2">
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
        </div>
      )}
    </Card>
  );
}
