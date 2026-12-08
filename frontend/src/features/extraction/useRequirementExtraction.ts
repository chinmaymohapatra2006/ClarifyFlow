import { useCallback, useEffect, useRef, useState } from "react";
import { ApiClientError } from "../../api/client";
import { extractProjectRequirements, getLatestExtraction } from "../../api/projects";
import type { ExtractionRunResult } from "../../types/contracts";

export function useRequirementExtraction(options: {
  projectId: string;
  isBackendSynced: boolean;
  sourcesSignature: string;
  enabled?: boolean;
}) {
  const { projectId, isBackendSynced, sourcesSignature, enabled = true } = options;
  const loadedKeyRef = useRef<string | null>(null);
  const loadKey = `${projectId}:${sourcesSignature}`;

  const [runResult, setRunResult] = useState<ExtractionRunResult | null>(null);
  const [capturedSignature, setCapturedSignature] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const inFlightRef = useRef(false);
  const activeLoadKeyRef = useRef(loadKey);
  activeLoadKeyRef.current = loadKey;

  const refreshExtraction = useCallback(async () => {
    if (!isBackendSynced) return null;
    const expectedKey = loadKey;
    try {
      const latest = await getLatestExtraction(projectId);
      if (activeLoadKeyRef.current !== expectedKey) return null;
      setRunResult(latest);
      setCapturedSignature(latest.is_stale ? "__stale__" : sourcesSignature);
      setError(null);
      return latest;
    } catch (err) {
      if (activeLoadKeyRef.current !== expectedKey) return null;
      if (err instanceof ApiClientError && err.statusCode === 404) {
        return null;
      }
      setError(
        err instanceof ApiClientError ? err.message : "Unable to load extracted requirements."
      );
      return null;
    }
  }, [projectId, isBackendSynced, sourcesSignature, loadKey]);

  useEffect(() => {
    loadedKeyRef.current = null;
    setRunResult(null);
    setCapturedSignature(null);
    setError(null);
  }, [projectId, isBackendSynced, sourcesSignature]);

  useEffect(() => {
    if (!isBackendSynced || !enabled || loadedKeyRef.current === loadKey) return;

    let active = true;
    void (async () => {
      try {
        const latest = await getLatestExtraction(projectId);
        if (active) {
          loadedKeyRef.current = loadKey;
          setRunResult(latest);
          setCapturedSignature(latest.is_stale ? "__stale__" : sourcesSignature);
        }
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiClientError && err.statusCode === 404) {
          loadedKeyRef.current = loadKey;
          return;
        }
        setError(
          err instanceof ApiClientError ? err.message : "Unable to load extracted requirements."
        );
      }
    })();

    return () => {
      active = false;
    };
  }, [projectId, isBackendSynced, sourcesSignature, enabled, loadKey]);

  const runExtraction = useCallback(async (): Promise<ExtractionRunResult | null> => {
    if (!isBackendSynced || inFlightRef.current) return null;

    const expectedKey = loadKey;
    inFlightRef.current = true;
    setIsProcessing(true);
    setError(null);

    try {
      const result = await extractProjectRequirements(projectId);
      if (activeLoadKeyRef.current !== expectedKey) return null;
      setRunResult(result);
      setCapturedSignature(result.is_stale ? "__stale__" : sourcesSignature);
      return result;
    } catch (err) {
      if (activeLoadKeyRef.current !== expectedKey) return null;
      const message =
        err instanceof ApiClientError
          ? err.message
          : "Requirement extraction failed. Your project information has been preserved.";
      setError(message);
      return null;
    } finally {
      inFlightRef.current = false;
      setIsProcessing(false);
    }
  }, [projectId, isBackendSynced, sourcesSignature, loadKey]);

  const isStale = Boolean(
    runResult &&
    (runResult.is_stale || (capturedSignature !== null && capturedSignature !== sourcesSignature))
  );

  return {
    runResult,
    isProcessing,
    error,
    isStale,
    refreshExtraction,
    runExtraction,
  };
}
