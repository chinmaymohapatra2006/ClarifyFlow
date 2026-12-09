import { CheckSquare } from "lucide-react";
import { RequireAuthGate } from "../features/auth/AuthPanel";
import { ConnectivityBadge } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { ProjectStageDirectory } from "../features/project-intake/components/ProjectStageDirectory";
import { AppShell } from "../shared/layout/AppShell";

export function RequirementsPage() {
  const { state } = useBackendHealth();

  return (
    <AppShell pageTitle="Requirements" headerStatus={<ConnectivityBadge state={state} />}>
      <RequireAuthGate>
        <ProjectStageDirectory
          pageHeading="Requirements"
          title="Extracted Requirements & Evidence (Engine 1)"
          description="Select a project to run Engine 1 requirement extraction, inspect extracted candidates, and verify exact quotations against original client sources."
          targetTab="extract"
          actionLabel="Open Requirements"
          emptyDescription="Create a project and add at least one client source before running Engine 1 requirement extraction."
          icon={CheckSquare}
        />
      </RequireAuthGate>
    </AppShell>
  );
}
