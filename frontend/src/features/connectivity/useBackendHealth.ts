import { useCallback, useEffect, useRef, useState } from "react";
import { fetchBackendHealth } from "../../api/health";
import { ApiClientError } from "../../api/client";
import type { HealthResponse } from "../../types/api";

export type ConnectivityState =
  | { status: "checking" }
  | { status: "connected"; data: HealthResponse }
  | { status: "error"; message: string };

export function useBackendHealth() {
  const [state, setState] = useState<ConnectivityState>({ status: "checking" });
  const activeControllerRef = useRef<AbortController | null>(null);

  const checkHealth = useCallback(async () => {
    activeControllerRef.current?.abort();
    const controller = new AbortController();
    activeControllerRef.current = controller;

    setState({ status: "checking" });

    try {
      const data = await fetchBackendHealth(controller.signal);
      if (!controller.signal.aborted) {
        setState({ status: "connected", data });
      }
    } catch (error) {
      if (controller.signal.aborted) {
        return;
      }
      const message =
        error instanceof ApiClientError
          ? error.message
          : "Unable to verify backend connectivity.";
      setState({ status: "error", message });
    }
  }, []);

  useEffect(() => {
    void checkHealth();
    return () => {
      activeControllerRef.current?.abort();
    };
  }, [checkHealth]);

  return { state, retry: checkHealth };
}
