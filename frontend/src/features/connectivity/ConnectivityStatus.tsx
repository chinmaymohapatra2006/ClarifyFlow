import { RefreshCw, Wifi, WifiOff } from "lucide-react";
import { env } from "../../config/env";
import { Badge } from "../../shared/components/Badge";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import { ErrorState, LoadingIndicator } from "../../shared/components/Feedback";
import type { ConnectivityState } from "./useBackendHealth";

interface ConnectivityBadgeProps {
  state: ConnectivityState;
}

export function ConnectivityBadge({ state }: ConnectivityBadgeProps) {
  if (state.status === "checking") {
    return <Badge tone="warning">Checking backend…</Badge>;
  }
  if (state.status === "connected") {
    return (
      <Badge tone="success">
        <Wifi className="h-3 w-3" aria-hidden="true" />
        <span>Backend connected (v{state.data.version})</span>
      </Badge>
    );
  }
  return (
    <Badge tone="error">
      <WifiOff className="h-3 w-3" aria-hidden="true" />
      <span>Backend unreachable</span>
    </Badge>
  );
}

interface ConnectivityPanelProps {
  state: ConnectivityState;
  onRetry: () => void;
}

export function ConnectivityPanel({ state, onRetry }: ConnectivityPanelProps) {
  return (
    <Card
      title="Backend Connectivity"
      subtitle={`Configured API base URL: ${env.apiBaseUrl}`}
    >
      <div className="space-y-4">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1.5">
            <ConnectivityBadge state={state} />
            {state.status === "checking" && (
              <LoadingIndicator label="Contacting /api/health…" />
            )}
            {state.status === "connected" && (
              <p className="text-sm text-[var(--cf-text-secondary)]">
                Service{" "}
                <code className="rounded bg-[var(--cf-surface-muted)] px-1.5 py-0.5 text-xs">
                  {state.data.service}
                </code>{" "}
                responded with status{" "}
                <code className="rounded bg-[var(--cf-surface-muted)] px-1.5 py-0.5 text-xs">
                  {state.data.status}
                </code>
                .
              </p>
            )}
          </div>

          <Button
            variant="outline"
            size="sm"
            onClick={onRetry}
            isLoading={state.status === "checking"}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{state.status === "checking" ? "Checking…" : "Retry Check"}</span>
          </Button>
        </div>

        {state.status === "error" && (
          <ErrorState
            title="Backend connection failed"
            message={state.message}
            onRetry={onRetry}
            retryLabel="Retry Connection"
          />
        )}
      </div>
    </Card>
  );
}
