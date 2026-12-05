import { MessageSquareMore } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiClientError } from "../api/client";
import { listProjects } from "../api/projects";
import { getCategoryLabel } from "../config/categories";
import { useAuth } from "../features/auth/AuthContext";
import { RequireAuthGate } from "../features/auth/AuthPanel";
import { ConnectivityBadge } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { Badge } from "../shared/components/Badge";
import { Button } from "../shared/components/Button";
import { Card } from "../shared/components/Card";
import { EmptyState, ErrorState, LoadingIndicator } from "../shared/components/Feedback";
import { AppShell } from "../shared/layout/AppShell";
import type { ProjectSummaryResponse } from "../types/contracts";

function ClarificationsDirectoryContent() {
  const { authRequired, session } = useAuth();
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
      <Card>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <MessageSquareMore className="h-4 w-4 text-[var(--cf-primary)]" aria-hidden="true" />
              <h2 className="text-base font-semibold text-[var(--cf-text-primary)]">
                Client Clarifications &amp; Decision Ownership
              </h2>
            </div>
            <p className="text-sm text-[var(--cf-text-secondary)]">
              Open a project workspace to review Engine 2 unresolved items, generate prioritized
              questions, assign Decision Ownership, and record client notes.
            </p>
          </div>
          <Link to="/projects/new">
            <Button variant="primary" size="sm">
              Start New Project
            </Button>
          </Link>
        </div>
      </Card>

      {loading && (
        <Card>
          <LoadingIndicator label="Loading projects for clarification…" />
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
            description="Create a project and run Extraction + Ambiguity Analysis to generate clarification questions."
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
            <Card key={proj.project_id} className="flex flex-col justify-between gap-3">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge tone="neutral">{getCategoryLabel(proj.category)}</Badge>
                  <span className="font-mono text-xs text-[var(--cf-text-muted)]">
                    {proj.workflow_status}
                  </span>
                </div>
                <h3 className="text-base font-semibold text-[var(--cf-text-primary)]">
                  {proj.title}
                </h3>
                <p className="text-xs text-[var(--cf-text-muted)]">
                  {proj.source_count} source(s)
                </p>
              </div>
              <div>
                <Link to={`/projects/new?projectId=${encodeURIComponent(proj.project_id)}&tab=clarifications`}>
                  <Button variant="outline" size="sm">
                    Open Clarifications Workflow
                  </Button>
                </Link>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

export function ClarificationsPage() {
  const { state } = useBackendHealth();

  return (
    <AppShell pageTitle="Clarifications" headerStatus={<ConnectivityBadge state={state} />}>
      <RequireAuthGate>
        <ClarificationsDirectoryContent />
      </RequireAuthGate>
    </AppShell>
  );
}
