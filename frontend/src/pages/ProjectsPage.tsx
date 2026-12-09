import {
  FileText,
  FolderOpen,
  FolderPlus,
  MessageSquareMore,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ApiClientError } from "../api/client";
import { deleteProject, listProjects } from "../api/projects";
import { getCategoryLabel, PROJECT_CATEGORIES } from "../config/categories";
import { useAuth } from "../features/auth/AuthContext";
import { RequireAuthGate } from "../features/auth/AuthPanel";
import { ConnectivityBadge } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { useOptionalActiveProject } from "../features/project-intake/ActiveProjectContext";
import { Badge } from "../shared/components/Badge";
import { Button } from "../shared/components/Button";
import { Card } from "../shared/components/Card";
import { Dialog } from "../shared/components/Dialog";
import { EmptyState, ErrorState, LoadingIndicator } from "../shared/components/Feedback";
import { Input, Select } from "../shared/components/FormControls";
import { useToast } from "../shared/components/ToastContext";
import { AppShell } from "../shared/layout/AppShell";
import { formatTimestamp, formatWorkflowStatus } from "../shared/utils/formatters";
import type { ProjectSummaryResponse } from "../types/contracts";

function SavedProjectsContent() {
  const { notify } = useToast();
  const { storageMode, authRequired, session } = useAuth();
  const projectCtx = useOptionalActiveProject();

  const [projects, setProjects] = useState<ProjectSummaryResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("all");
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

  const filteredProjects = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return projects.filter((proj) => {
      if (categoryFilter !== "all" && proj.category !== categoryFilter) {
        return false;
      }
      if (!query) return true;
      return (
        proj.title.toLowerCase().includes(query) ||
        (proj.description ?? "").toLowerCase().includes(query)
      );
    });
  }, [projects, searchQuery, categoryFilter]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <h1 className="text-2xl font-bold tracking-tight text-[var(--cf-text-primary)] sm:text-3xl">
            Saved Projects
          </h1>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={storageMode === "supabase" ? "success" : "warning"}>
              {storageMode === "supabase"
                ? "Supabase PostgreSQL Persistence"
                : "Development Memory Storage"}
            </Badge>
            {!loading && !error && (
              <Badge tone="neutral">
                {projects.length} project{projects.length === 1 ? "" : "s"}
              </Badge>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void loadProjects()}
            disabled={loading}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Refresh</span>
          </Button>
          <Link to="/projects/new?new=1">
            <Button variant="primary" size="sm">
              <FolderPlus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>New Project</span>
            </Button>
          </Link>
        </div>
      </div>

      {!loading && !error && projects.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-[1fr_14rem]">
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--cf-text-muted)]"
              aria-hidden="true"
            />
            <Input
              type="search"
              aria-label="Filter saved projects by title or description"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter projects by title or description…"
              className="pl-9"
            />
          </div>
          <Select
            aria-label="Filter saved projects by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            options={[
              { value: "all", label: "All categories" },
              ...PROJECT_CATEGORIES.map((cat) => ({ value: cat.id, label: cat.label })),
            ]}
          />
        </div>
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
            title="No projects yet. Create your first ClarifyFlow project."
            description="Start by entering project metadata, written client requests, and call or meeting notes."
            action={
              <Link to="/projects/new?new=1">
                <Button variant="primary">Create First Project</Button>
              </Link>
            }
          />
        </Card>
      )}

      {!loading && !error && projects.length > 0 && filteredProjects.length === 0 && (
        <Card>
          <EmptyState
            title="No matching projects"
            description="Try clearing your search or selecting All categories."
            action={
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setSearchQuery("");
                  setCategoryFilter("all");
                }}
              >
                Reset Filters
              </Button>
            }
          />
        </Card>
      )}

      {!loading && !error && filteredProjects.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2">
          {filteredProjects.map((proj) => (
            <Card key={proj.project_id} interactive className="flex flex-col justify-between">
              <div className="min-w-0 space-y-2">
                <h2 className="break-words text-base font-bold text-[var(--cf-text-primary)]">
                  {proj.title}
                </h2>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="neutral">{getCategoryLabel(proj.category)}</Badge>
                  <Badge tone="neutral">{formatWorkflowStatus(proj.workflow_status)}</Badge>
                </div>
                {proj.description && (
                  <p className="line-clamp-2 text-sm text-[var(--cf-text-secondary)]">
                    {proj.description}
                  </p>
                )}
                <p className="text-xs text-[var(--cf-text-muted)]">
                  {proj.source_count} source{proj.source_count === 1 ? "" : "s"} · Updated{" "}
                  {formatTimestamp(proj.updated_at)}
                </p>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--cf-border)] pt-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Link
                    to={`/projects/new?projectId=${encodeURIComponent(proj.project_id)}&tab=clarifications`}
                  >
                    <Button variant="ghost" size="sm" title="Open Clarifications">
                      <MessageSquareMore className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Clarifications</span>
                    </Button>
                  </Link>
                  <Link
                    to={`/projects/new?projectId=${encodeURIComponent(proj.project_id)}&tab=brief`}
                  >
                    <Button variant="ghost" size="sm" title="Open Project Brief">
                      <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Brief</span>
                    </Button>
                  </Link>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="dangerOutline"
                    size="sm"
                    aria-label={`Delete ${proj.title}`}
                    onClick={() => setPendingDelete(proj)}
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Delete</span>
                  </Button>
                  <Link to={`/projects/new?projectId=${encodeURIComponent(proj.project_id)}`}>
                    <Button variant="primary" size="sm">
                      <FolderOpen className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Open Project</span>
                    </Button>
                  </Link>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Dialog
        open={pendingDelete !== null}
        onClose={() => {
          if (!deleting) setPendingDelete(null);
        }}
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
                  if (projectCtx?.activeProject?.projectId === pendingDelete.project_id) {
                    projectCtx.clearActiveProject();
                  }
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
