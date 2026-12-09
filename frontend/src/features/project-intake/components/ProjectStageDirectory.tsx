import { ArrowRight, FolderPlus, RefreshCw, type LucideIcon } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiClientError } from "../../../api/client";
import { listProjects } from "../../../api/projects";
import { getCategoryLabel } from "../../../config/categories";
import { Badge } from "../../../shared/components/Badge";
import { Button } from "../../../shared/components/Button";
import { Card } from "../../../shared/components/Card";
import { EmptyState, ErrorState, LoadingIndicator } from "../../../shared/components/Feedback";
import { formatTimestamp, formatWorkflowStatus } from "../../../shared/utils/formatters";
import type { ProjectSummaryResponse, WorkspaceTabId } from "../../../types/contracts";
import { useAuth } from "../../auth/AuthContext";
import { useOptionalActiveProject } from "../ActiveProjectContext";

interface ProjectStageDirectoryProps {
  pageHeading?: string;
  title: string;
  description: string;
  targetTab: WorkspaceTabId;
  actionLabel: string;
  emptyDescription: string;
  icon: LucideIcon;
}

export function ProjectStageDirectory({
  pageHeading,
  title,
  description,
  targetTab,
  actionLabel,
  emptyDescription,
  icon: Icon,
}: ProjectStageDirectoryProps) {
  const { authRequired, session } = useAuth();
  const projectCtx = useOptionalActiveProject();
  const activeProject = projectCtx?.activeProject ?? null;

  const [projects, setProjects] = useState<ProjectSummaryResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await listProjects();
      setProjects(response.items);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Unable to load saved projects.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (authRequired && !session) return;
    void loadProjects();
  }, [authRequired, session, loadProjects]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-[var(--cf-primary)]">
            <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>{title}</span>
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-[var(--cf-text-primary)] sm:text-3xl">
            {pageHeading ?? title}
          </h1>
          <p className="cf-prose-width text-sm text-[var(--cf-text-secondary)]">{description}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <Button
            variant="outline"
            size="sm"
            disabled={loading}
            onClick={() => void loadProjects()}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Refresh</span>
          </Button>
          <Link to="/projects/new?new=1">
            <Button variant="primary" size="sm">
              <FolderPlus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Start New Project</span>
            </Button>
          </Link>
        </div>
      </div>

      {activeProject && (
        <Card className="border-[var(--cf-primary)]/40 bg-[var(--cf-primary-subtle)]/35">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0 space-y-1">
              <p className="text-xs font-semibold uppercase tracking-wide text-[var(--cf-primary)]">
                Current Active Project
              </p>
              <p className="truncate text-base font-semibold text-[var(--cf-text-primary)]">
                {activeProject.title}
              </p>
              <p className="text-xs text-[var(--cf-text-secondary)]">
                {getCategoryLabel(activeProject.category)} ·{" "}
                {formatWorkflowStatus(activeProject.workflowStatus)} · {activeProject.sourceCount}{" "}
                source{activeProject.sourceCount === 1 ? "" : "s"}
              </p>
            </div>
            <Link
              to={`/projects/new?projectId=${encodeURIComponent(activeProject.projectId)}&tab=${targetTab}`}
              className="shrink-0"
            >
              <Button variant="primary" size="sm">
                <span>{actionLabel}</span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Button>
            </Link>
          </div>
        </Card>
      )}

      {loading && (
        <Card>
          <LoadingIndicator label="Loading saved projects…" />
        </Card>
      )}

      {!loading && error && (
        <ErrorState
          title="Unable to load projects"
          message={error}
          onRetry={() => void loadProjects()}
        />
      )}

      {!loading && !error && projects.length === 0 && (
        <Card>
          <EmptyState
            title="No saved projects yet"
            description={emptyDescription}
            action={
              <Link to="/projects/new?new=1">
                <Button variant="primary">Create First Project</Button>
              </Link>
            }
          />
        </Card>
      )}

      {!loading && !error && projects.length > 0 && (
        <Card noPadding className="overflow-hidden">
          <div className="hidden sm:grid sm:grid-cols-[1fr_11.5rem_14.5rem] items-center gap-4 border-b border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/60 px-6 py-3 text-xs font-semibold text-[var(--cf-text-muted)]">
            <span>Project</span>
            <span>Status</span>
            <span className="text-right">Action</span>
          </div>
          <div className="divide-y divide-[var(--cf-border)]">
            {projects.map((proj) => (
              <div
                key={proj.project_id}
                className="flex flex-col gap-3 px-5 py-4 transition-colors hover:bg-[var(--cf-surface-hover)] sm:grid sm:grid-cols-[1fr_11.5rem_14.5rem] sm:items-center sm:gap-4 sm:px-6"
              >
                <div className="min-w-0 space-y-1">
                  <h2 className="break-words text-sm sm:text-base font-semibold text-[var(--cf-text-primary)]">
                    {proj.title}
                  </h2>
                  {proj.description && (
                    <p className="line-clamp-2 text-xs text-[var(--cf-text-secondary)]">
                      {proj.description}
                    </p>
                  )}
                  <p className="text-xs text-[var(--cf-text-muted)]">
                    {getCategoryLabel(proj.category)} · {proj.source_count} source
                    {proj.source_count === 1 ? "" : "s"} · Updated{" "}
                    {formatTimestamp(proj.updated_at)}
                  </p>
                </div>

                <div>
                  <Badge tone="neutral">{formatWorkflowStatus(proj.workflow_status)}</Badge>
                </div>

                <div className="sm:flex sm:justify-end">
                  <Link
                    to={`/projects/new?projectId=${encodeURIComponent(proj.project_id)}&tab=${targetTab}`}
                  >
                    <Button variant="soft" size="sm">
                      <span>{actionLabel}</span>
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                  </Link>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
