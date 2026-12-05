import { FolderOpen, FolderPlus, RefreshCw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiClientError } from "../api/client";
import { deleteProject, listProjects } from "../api/projects";
import { getCategoryLabel } from "../config/categories";
import { RequireAuthGate } from "../features/auth/AuthPanel";
import { useAuth } from "../features/auth/AuthContext";
import { ConnectivityBadge } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { Badge } from "../shared/components/Badge";
import { Button } from "../shared/components/Button";
import { Card } from "../shared/components/Card";
import { Dialog } from "../shared/components/Dialog";
import { EmptyState, ErrorState, LoadingIndicator } from "../shared/components/Feedback";
import { useToast } from "../shared/components/ToastContext";
import { AppShell } from "../shared/layout/AppShell";
import type { ProjectSummaryResponse } from "../types/contracts";

function SavedProjectsContent() {
  const { notify } = useToast();
  const { storageMode, authRequired, session } = useAuth();
  const [projects, setProjects] = useState<ProjectSummaryResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<ProjectSummaryResponse | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await listProjects();
      setProjects(response.items);
    } catch (err) {
      const message =
        err instanceof ApiClientError ? err.message : "Unable to load saved projects.";
      setError(message);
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
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={storageMode === "supabase" ? "success" : "warning"}>
            {storageMode === "supabase"
              ? "Supabase PostgreSQL Persistence"
              : "Development Memory Storage"}
          </Badge>
        </div>

        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadProjects()} disabled={loading}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Refresh</span>
          </Button>
          <Link to="/projects/new">
            <Button variant="primary" size="sm">
              <FolderPlus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>New Project</span>
            </Button>
          </Link>
        </div>
      </div>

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
            title="No projects yet. Create your first ClarifyFlow project."
            description="Start by entering project metadata, written client requests, and call or meeting notes."
            action={
              <Link to="/projects/new">
                <Button variant="primary">Create First Project</Button>
              </Link>
            }
          />
        </Card>
      )}

      {!loading && !error && projects.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2">
          {projects.map((proj) => (
            <Card key={proj.project_id} interactive className="flex flex-col justify-between">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge tone="neutral">{getCategoryLabel(proj.category)}</Badge>
                  <span className="font-mono text-xs text-[var(--cf-text-muted)]">
                    {proj.workflow_status}
                  </span>
                </div>
                <h2 className="text-base font-semibold text-[var(--cf-text-primary)]">
                  {proj.title}
                </h2>
                {proj.description && (
                  <p className="line-clamp-2 text-sm text-[var(--cf-text-secondary)]">
                    {proj.description}
                  </p>
                )}
                <p className="text-xs text-[var(--cf-text-muted)]">
                  {proj.source_count} source{proj.source_count === 1 ? "" : "s"} · Updated{" "}
                  {new Date(proj.updated_at).toLocaleString()}
                </p>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-[var(--cf-border)] pt-3">
                <Button
                  variant="outline"
                  size="sm"
                  aria-label={`Delete ${proj.title}`}
                  onClick={() => setPendingDelete(proj)}
                >
                  <Trash2 className="h-3.5 w-3.5 text-[var(--cf-danger)]" aria-hidden="true" />
                  <span>Delete</span>
                </Button>
                <Link to={`/projects/new?projectId=${encodeURIComponent(proj.project_id)}`}>
                  <Button variant="primary" size="sm">
                    <FolderOpen className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Open Project</span>
                  </Button>
                </Link>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Dialog
        open={pendingDelete !== null}
        onClose={() => setPendingDelete(null)}
        title="Delete Project"
        description={
          pendingDelete
            ? `Permanently delete '${pendingDelete.title}' and all its sources?`
            : undefined
        }
        footer={
          <>
            <Button variant="outline" disabled={deleting} onClick={() => setPendingDelete(null)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              isLoading={deleting}
              onClick={async () => {
                if (!pendingDelete) return;
                setDeleting(true);
                try {
                  await deleteProject(pendingDelete.project_id);
                  setProjects((prev) =>
                    prev.filter((item) => item.project_id !== pendingDelete.project_id)
                  );
                  setPendingDelete(null);
                  notify({ tone: "info", title: "Project deleted" });
                } catch (err) {
                  notify({
                    tone: "error",
                    title: "Unable to delete project",
                    message: err instanceof ApiClientError ? err.message : undefined,
                  });
                } finally {
                  setDeleting(false);
                }
              }}
            >
              Confirm Delete
            </Button>
          </>
        }
      >
        <p>This removes the project and all associated client sources.</p>
      </Dialog>
    </div>
  );
}

export function ProjectsPage() {
  const { state } = useBackendHealth();

  return (
    <AppShell pageTitle="Saved Projects" headerStatus={<ConnectivityBadge state={state} />}>
      <RequireAuthGate>
        <SavedProjectsContent />
      </RequireAuthGate>
    </AppShell>
  );
}
