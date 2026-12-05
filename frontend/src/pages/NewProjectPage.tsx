import { useSearchParams } from "react-router-dom";
import { RequireAuthGate } from "../features/auth/AuthPanel";
import { ConnectivityBadge } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { useOptionalActiveProject } from "../features/project-intake/ActiveProjectContext";
import { ProjectIntakeWorkspace } from "../features/project-intake/ProjectIntakeWorkspace";
import { AppShell } from "../shared/layout/AppShell";

export function NewProjectPage() {
  const { state } = useBackendHealth();
  const [searchParams] = useSearchParams();
  const projectCtx = useOptionalActiveProject();

  const isExplicitNew = searchParams.get("new") === "1";
  const initialProjectId = isExplicitNew ? null : searchParams.get("projectId");
  const initialTab = searchParams.get("tab");

  const pageTitle =
    initialProjectId && projectCtx?.activeProject?.projectId === initialProjectId
      ? projectCtx.activeProject.title
      : "New Project Intake";

  return (
    <AppShell pageTitle={pageTitle} headerStatus={<ConnectivityBadge state={state} />}>
      <RequireAuthGate>
        <ProjectIntakeWorkspace
          initialProjectId={initialProjectId}
          initialTab={initialTab}
          isExplicitNew={isExplicitNew}
        />
      </RequireAuthGate>
    </AppShell>
  );
}
