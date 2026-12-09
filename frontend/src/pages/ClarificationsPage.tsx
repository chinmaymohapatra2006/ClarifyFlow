import { MessageSquareMore } from "lucide-react";
import { RequireAuthGate } from "../features/auth/AuthPanel";
import { ConnectivityBadge } from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { ProjectStageDirectory } from "../features/project-intake/components/ProjectStageDirectory";
import { AppShell } from "../shared/layout/AppShell";

export function ClarificationsPage() {
  const { state } = useBackendHealth();

  return (
    <AppShell pageTitle="Clarifications" headerStatus={<ConnectivityBadge state={state} />}>
      <RequireAuthGate>
        <ProjectStageDirectory
          pageHeading="Clarifications"
          title="Client Clarifications & Decision Ownership (Engine 3)"
          description="Open a project workspace to review Engine 2 unresolved items, generate prioritized questions, assign Decision Ownership, record client notes, and review reconciliation proposals."
          targetTab="clarifications"
          actionLabel="Open Clarifications Workflow"
          emptyDescription="Create a project and run Extraction + Ambiguity Analysis to generate clarification questions."
          icon={MessageSquareMore}
        />
      </RequireAuthGate>
    </AppShell>
  );
}
