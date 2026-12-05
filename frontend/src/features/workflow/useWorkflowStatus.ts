import { useCallback, useEffect, useRef, useState } from "react";
import { ApiClientError } from "../../api/client";
import { getProjectWorkflow, runWorkflowStep } from "../../api/projects";
import type {
  WorkflowRunStepRequest,
  WorkflowRunStepResult,
  WorkflowStatusResponse,
} from "../../types/contracts";

export function useWorkflowStatus(options: {
  projectId: string;
  isBackendSynced: boolean;
  sourcesSignature: string;
}) {
  const { projectId, isBackendSynced, sourcesSignature } = options;

  const [workflow, setWorkflow] = useState<WorkflowStatusResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isRunningStep, setIsRunningStep] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const stepInFlightRef = useRef(false);

  const refreshWorkflow = useCallback(async (): Promise<WorkflowStatusResponse | null> => {
    if (!isBackendSynced) return null;
    setIsLoading(true);
    setError(null);
    try {
      const data = await getProjectWorkflow(projectId);
      setWorkflow(data);
      return data;
    } catch (err) {
      if (err instanceof ApiClientError && err.statusCode === 404) {
        return null;
      }
      setError(
        err instanceof ApiClientError
          ? err.message
          : "Unable to load project workflow status."
      );
      return null;
    } finally {
      setIsLoading(false);
    }
  }, [projectId, isBackendSynced]);

  useEffect(() => {
    setWorkflow(null);
    setError(null);
    if (!isBackendSynced) return;
    void refreshWorkflow();
  }, [projectId, isBackendSynced, sourcesSignature, refreshWorkflow]);

  const executeStep = useCallback(
    async (payload?: WorkflowRunStepRequest): Promise<WorkflowRunStepResult | null> => {
      if (!isBackendSynced || stepInFlightRef.current) return null;
      stepInFlightRef.current = true;
      setIsRunningStep(true);
      setError(null);
      try {
        const result = await runWorkflowStep(projectId, payload);
        setWorkflow(result.workflow);
        return result;
      } catch (err) {
        const message =
          err instanceof ApiClientError
            ? err.message
            : "Workflow stage failed. Previous project records remain preserved.";
        setError(message);
        await refreshWorkflow();
        return null;
      } finally {
        stepInFlightRef.current = false;
        setIsRunningStep(false);
      }
    },
    [projectId, isBackendSynced, refreshWorkflow]
  );

  return {
    workflow,
    isLoading,
    isRunningStep,
    error,
    refreshWorkflow,
    executeStep,
  };
}
