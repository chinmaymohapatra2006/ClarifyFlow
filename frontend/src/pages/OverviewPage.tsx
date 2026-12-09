import {
  ArrowRight,
  CheckCircle2,
  ClipboardList,
  FileCheck2,
  FolderKanban,
  FolderPlus,
  LogIn,
  MessageSquareText,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiClientError } from "../api/client";
import { getProjectWorkflow, listProjects } from "../api/projects";
import { getCategoryLabel } from "../config/categories";
import { useOptionalAuth } from "../features/auth/AuthContext";
import { ConnectivityBadge, ConnectivityPanel } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { useOptionalActiveProject } from "../features/project-intake/ActiveProjectContext";
import { Badge } from "../shared/components/Badge";
import { Button } from "../shared/components/Button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../shared/components/Card";
import { ErrorState, LoadingIndicator } from "../shared/components/Feedback";
import { AppShell } from "../shared/layout/AppShell";
import {
  formatApprovalState,
  formatStageStatus,
  formatTimestamp,
  formatWorkflowStatus,
} from "../shared/utils/formatters";
import type { ProjectSummaryResponse, WorkflowStatusResponse } from "../types/contracts";

const WORKFLOW_STAGES = [
  {
    step: "1",
    title: "Capture the request",
    description:
      "Record written client messages, emails, and manual call or meeting notes while preserving original provenance.",
    icon: ClipboardList,
  },
  {
    step: "2",
    title: "Review the requirements",
    description:
      "Extract candidate requirements backed by verified quotes, and separate Confirmed, Unclear, Missing, and Conflict items.",
    icon: CheckCircle2,
  },
  {
    step: "3",
    title: "Clarify decisions",
    description:
      "Generate prioritized client questions, assign Decision Ownership, record answers, and review draft reconciliation updates.",
    icon: MessageSquareText,
  },
  {
    step: "4",
    title: "Prepare the brief",
    description:
      "Compile an editable, versioned project brief that keeps client-approved deliverables strictly separate from preliminary scope.",
    icon: FileCheck2,
  },
];

export function OverviewPage() {
  const { state, retry } = useBackendHealth();
  const auth = useOptionalAuth();
  const projectCtx = useOptionalActiveProject();

  const [projects, setProjects] = useState<ProjectSummaryResponse[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [projectsError, setProjectsError] = useState<string | null>(null);
  const [featuredWorkflow, setFeaturedWorkflow] = useState<WorkflowStatusResponse | null>(null);

  const authReady = !auth?.isLoading && (!auth?.authRequired || Boolean(auth?.session));

  const loadDashboardData = useCallback(async () => {
    if (!authReady) {
      setProjects([]);
      setProjectsError(null);
      setFeaturedWorkflow(null);
      return;
    }
    setProjectsLoading(true);
    setProjectsError(null);
    try {
      const response = await listProjects();
      const items = response.items ?? [];
      setProjects(items);

      const preferredId =
        projectCtx?.activeProject?.projectId &&
        items.some((p) => p.project_id === projectCtx.activeProject?.projectId)
          ? projectCtx.activeProject.projectId
          : items[0]?.project_id;

      if (preferredId) {
        try {
          const wf = await getProjectWorkflow(preferredId);
          setFeaturedWorkflow(wf);
        } catch {
          setFeaturedWorkflow(null);
        }
      } else {
        setFeaturedWorkflow(null);
      }
    } catch (err) {
      setProjects([]);
      setFeaturedWorkflow(null);
      setProjectsError(
        err instanceof ApiClientError ? err.message : "Unable to load saved projects."
      );
    } finally {
      setProjectsLoading(false);
    }
  }, [authReady, projectCtx?.activeProject?.projectId]);

  useEffect(() => {
    if (!authReady) {
      setProjects([]);
      setFeaturedWorkflow(null);
      setProjectsError(null);
      setProjectsLoading(false);
      return;
    }
    if (state.status === "connected") {
      void loadDashboardData();
    }
  }, [state.status, authReady, loadDashboardData]);

  const featuredProject = featuredWorkflow
    ? (projects.find((p) => p.project_id === featuredWorkflow.project_id) ?? projects[0])
    : projects[0];

  const currentStage = featuredWorkflow?.stages.find(
    (s) => s.stage === featuredWorkflow.current_stage
  );
  const nextRecommended =
    featuredWorkflow?.next_actions.find((a) => a.is_recommended) ??
    featuredWorkflow?.next_actions[0];

  const analysisStage = featuredWorkflow?.stages.find((s) => s.stage === "analysis");
  const clarificationStage = featuredWorkflow?.stages.find(
    (s) => s.stage === "clarification_generation"
  );
  const briefStage = featuredWorkflow?.stages.find((s) => s.stage === "brief_generation");

  return (
    <AppShell pageTitle="Overview" headerStatus={<ConnectivityBadge state={state} />}>
      <div className="space-y-6">
        <Card className="border-[#c7d2fe]/70 bg-gradient-to-br from-[#eef2ff]/90 via-[#f5f3ff]/75 to-[var(--cf-surface)] dark:border-[var(--cf-border)] dark:from-[var(--cf-primary-subtle)]/35 dark:via-[var(--cf-surface)] dark:to-[var(--cf-surface)]">
          <CardHeader>
            <p className="text-xs font-semibold text-[var(--cf-primary)]">Overview</p>
            <CardTitle className="text-xl font-bold tracking-tight sm:text-2xl">
              Turn unclear client requests into clear project requirements.
            </CardTitle>
            <CardDescription className="cf-prose-width text-sm sm:text-base">
              Capture client messages and call notes, verify requirements, surface open decisions,
              and generate client-ready project briefs.
            </CardDescription>
            <div className="flex flex-wrap items-center gap-2.5 pt-2">
              <Link to="/projects/new?new=1">
                <Button variant="primary">
                  <FolderPlus className="h-4 w-4" aria-hidden="true" />
                  <span>Start New Project Intake</span>
                </Button>
              </Link>
              <Link to="/projects">
                <Button variant="outline">
                  <FolderKanban className="h-4 w-4" aria-hidden="true" />
                  <span>Saved Projects ({projects.length})</span>
                </Button>
              </Link>
            </div>
          </CardHeader>
        </Card>

        {auth?.authRequired && !auth?.session && !auth?.isLoading && (
          <Card>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <p className="text-sm font-semibold text-[var(--cf-text-primary)]">
                  Sign in required for persistent workspace projects
                </p>
                <p className="text-xs text-[var(--cf-text-secondary)]">
                  Sign in with your ClarifyFlow account to view or create your saved projects.
                </p>
              </div>
              <Link to="/projects" className="shrink-0">
                <Button variant="primary" size="sm">
                  <LogIn className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Sign In</span>
                </Button>
              </Link>
            </div>
          </Card>
        )}

        {projectsLoading && (
          <Card>
            <LoadingIndicator label="Loading current project status…" />
          </Card>
        )}

        {!projectsLoading && projectsError && (
          <ErrorState
            title="Unable to load dashboard projects"
            message={projectsError}
            onRetry={() => void loadDashboardData()}
          />
        )}

        {!projectsLoading && featuredProject && (
          <Card aria-labelledby="active-dashboard-heading">
            <div className="space-y-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 space-y-2">
                  <div>
                    <h2
                      id="active-dashboard-heading"
                      className="break-words text-lg font-bold text-[var(--cf-text-primary)] sm:text-xl"
                    >
                      {featuredProject.title}
                    </h2>
                    <p className="mt-0.5 text-xs text-[var(--cf-text-muted)]">
                      Last updated {formatTimestamp(featuredProject.updated_at)} ·{" "}
                      {featuredProject.source_count} source
                      {featuredProject.source_count === 1 ? "" : "s"} recorded
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="neutral">{getCategoryLabel(featuredProject.category)}</Badge>
                    <Badge tone="neutral">
                      {formatWorkflowStatus(featuredProject.workflow_status)}
                    </Badge>
                    {featuredWorkflow && (
                      <Badge
                        tone={
                          featuredWorkflow.brief_approval_state === "approved"
                            ? "success"
                            : "warning"
                        }
                      >
                        Approval: {formatApprovalState(featuredWorkflow.brief_approval_state)}
                      </Badge>
                    )}
                  </div>
                </div>

                <Link
                  to={`/projects/new?projectId=${encodeURIComponent(featuredProject.project_id)}${
                    nextRecommended ? `&tab=${nextRecommended.tab_id}` : ""
                  }`}
                  className="shrink-0"
                >
                  <Button variant="primary" size="sm">
                    <span>{nextRecommended ? nextRecommended.label : "Open Project"}</span>
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                </Link>
              </div>

              {featuredWorkflow && (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-primary)]/25 bg-[var(--cf-primary-subtle)]/75 p-3.5">
                    <p className="text-xs font-medium text-[var(--cf-primary)]">Current Stage</p>
                    <p className="mt-1 text-base font-bold text-[var(--cf-primary)]">
                      {currentStage?.label ?? "Project Intake"}
                    </p>
                    <p className="mt-0.5 text-xs text-[var(--cf-text-secondary)]">
                      {currentStage ? formatStageStatus(currentStage.status) : "Ready"}
                    </p>
                  </div>

                  <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/45 p-3.5">
                    <p className="text-xs text-[var(--cf-text-muted)]">Sources</p>
                    <p className="mt-1 text-base font-bold text-[var(--cf-text-primary)]">
                      {featuredWorkflow.source_count}
                    </p>
                    <p className="mt-0.5 text-xs text-[var(--cf-text-secondary)]">
                      Captured records
                    </p>
                  </div>

                  <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/45 p-3.5">
                    <p className="text-xs text-[var(--cf-text-muted)]">Clarifications</p>
                    <p className="mt-1 text-base font-bold text-[var(--cf-text-primary)]">
                      {clarificationStage ? clarificationStage.item_count : 0}
                    </p>
                    <p className="mt-0.5 text-xs text-[var(--cf-text-secondary)]">
                      {analysisStage?.status === "completed"
                        ? featuredWorkflow.zero_issues_outcome
                          ? "No open gaps found"
                          : "Questions tracked"
                        : "Run analysis first"}
                    </p>
                  </div>

                  <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/45 p-3.5">
                    <p className="text-xs text-[var(--cf-text-muted)]">Brief Status</p>
                    <p className="mt-1 text-base font-bold text-[var(--cf-text-primary)]">
                      {briefStage ? formatStageStatus(briefStage.status) : "Not Started"}
                    </p>
                    <p className="mt-0.5 text-xs text-[var(--cf-text-secondary)]">
                      {formatApprovalState(featuredWorkflow.brief_approval_state)}
                    </p>
                  </div>
                </div>
              )}

              {nextRecommended && (
                <p className="text-xs text-[var(--cf-text-secondary)]">
                  <strong className="text-[var(--cf-text-primary)]">Recommended next step:</strong>{" "}
                  {nextRecommended.description}
                </p>
              )}
            </div>
          </Card>
        )}

        <section aria-labelledby="workflow-heading" className="space-y-3">
          <h2
            id="workflow-heading"
            className="text-base font-semibold text-[var(--cf-text-primary)]"
          >
            Four-Stage Discovery Workflow
          </h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {WORKFLOW_STAGES.map((stage) => {
              const Icon = stage.icon;
              return (
                <Card key={stage.step} className="flex flex-col justify-between p-4 sm:p-5">
                  <CardContent className="space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--cf-radius-md)] bg-[var(--cf-primary-subtle)] text-xs font-semibold text-[var(--cf-primary)]">
                        {stage.step}
                      </span>
                      <Icon className="h-4 w-4 text-[var(--cf-text-muted)]" aria-hidden="true" />
                    </div>
                    <h3 className="text-sm font-semibold text-[var(--cf-text-primary)]">
                      {stage.title}
                    </h3>
                    <p className="text-xs leading-relaxed text-[var(--cf-text-secondary)]">
                      {stage.description}
                    </p>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </section>

        <ConnectivityPanel state={state} onRetry={() => void retry()} />
      </div>
    </AppShell>
  );
}
