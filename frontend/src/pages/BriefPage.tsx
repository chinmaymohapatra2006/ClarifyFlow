import { FileCheck2 } from "lucide-react";
import { RequireAuthGate } from "../features/auth/AuthPanel";
import { ConnectivityBadge } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { ProjectStageDirectory } from "../features/project-intake/components/ProjectStageDirectory";
import { AppShell } from "../shared/layout/AppShell";

export function BriefPage() {
  const { state } = useBackendHealth();

  return (
    <AppShell pageTitle="Project Brief" headerStatus={<ConnectivityBadge state={state} />}>
      <RequireAuthGate>
        <ProjectStageDirectory
          pageHeading="Project Brief"
          title="Evidence-Linked Project Briefs (Engine 4)"
          description="Open a project workspace to generate, inspect, edit, compare versions, and copy draft project briefs with separate client-approved and preliminary deliverables."
          targetTab="brief"
          actionLabel="Open Project Brief"
          emptyDescription="Create a project and run Extraction + Ambiguity Analysis to compose an initial draft brief."
          icon={FileCheck2}
        />
      </RequireAuthGate>
    </AppShell>
  );
}
