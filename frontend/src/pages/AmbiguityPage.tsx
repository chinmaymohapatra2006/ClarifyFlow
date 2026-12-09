import { ScanSearch } from "lucide-react";
import { RequireAuthGate } from "../features/auth/AuthPanel";
import { ConnectivityBadge } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { ProjectStageDirectory } from "../features/project-intake/components/ProjectStageDirectory";
import { AppShell } from "../shared/layout/AppShell";

export function AmbiguityPage() {
  const { state } = useBackendHealth();

  return (
    <AppShell pageTitle="Ambiguity Analysis" headerStatus={<ConnectivityBadge state={state} />}>
      <RequireAuthGate>
        <ProjectStageDirectory
          pageHeading="Ambiguity Analysis"
          title="Ambiguity & Missing-Information Analysis (Engine 2)"
          description="Open a project to review Confirmed vs. Unclear requirements, missing category decisions, and cross-source contradictions."
          targetTab="ambiguity"
          actionLabel="Open Ambiguity Analysis"
          emptyDescription="Create a project and extract requirements before running Engine 2 ambiguity analysis."
          icon={ScanSearch}
        />
      </RequireAuthGate>
    </AppShell>
  );
}
