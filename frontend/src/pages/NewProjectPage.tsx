import { useSearchParams } from "react-router-dom";
import { RequireAuthGate } from "../features/auth/AuthPanel";
import { ConnectivityBadge } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { ProjectIntakeWorkspace } from "../features/project-intake/ProjectIntakeWorkspace";
import { AppShell } from "../shared/layout/AppShell";

export function NewProjectPage() {
  const { state } = useBackendHealth();
  const [searchParams] = useSearchParams();
  const initialProjectId = searchParams.get("projectId");
  const initialTab = searchParams.get("tab");

  return (
    <AppShell pageTitle="New Project Intake" headerStatus={<ConnectivityBadge state={state} />}>
      <RequireAuthGate>
        <ProjectIntakeWorkspace initialProjectId={initialProjectId} initialTab={initialTab} />
      </RequireAuthGate>
    </AppShell>
  );
}
