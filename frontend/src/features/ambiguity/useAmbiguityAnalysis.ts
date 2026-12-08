import { useCallback, useEffect, useRef, useState } from "react";
import { ApiClientError } from "../../api/client";
import { analyzeProjectAmbiguity, getLatestAmbiguityAnalysis } from "../../api/projects";
import type { AmbiguityAnalysisResult, ExtractionRunResult } from "../../types/contracts";

export function useAmbiguityAnalysis(options: {
  projectId: string;
  isBackendSynced: boolean;
  sourcesSignature: string;
  extractionResult: ExtractionRunResult | null;
  isExtractionStale: boolean;
  enabled?: boolean;
}) {
  const {
    projectId,
    isBackendSynced,
    sourcesSignature,
    extractionResult,
    isExtractionStale,
    enabled = true,
  } = options;
  const loadedKeyRef = useRef<string | null>(null);
  const loadKey = `${projectId}:${sourcesSignature}`;

  const [analysisResult, setAnalysisResult] = useState<AmbiguityAnalysisResult | null>(null);
  const [capturedSignature, setCapturedSignature] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const inFlightRef = useRef(false);
  const activeLoadKeyRef = useRef(loadKey);
  activeLoadKeyRef.current = loadKey;

  const refreshAnalysis = useCallback(async () => {
    if (!isBackendSynced) return null;
    const expectedKey = loadKey;
    try {
      const latest = await getLatestAmbiguityAnalysis(projectId);
      if (activeLoadKeyRef.current !== expectedKey) return null;
      setAnalysisResult(latest);
      setCapturedSignature(latest.is_stale ? "__stale__" : sourcesSignature);
      setError(null);
      return latest;
    } catch (err) {
      if (activeLoadKeyRef.current !== expectedKey) return null;
      if (err instanceof ApiClientError && err.statusCode === 404) {
        return null;
      }
      setError(err instanceof ApiClientError ? err.message : "Unable to load ambiguity analysis.");
      return null;
    }
  }, [projectId, isBackendSynced, sourcesSignature, loadKey]);

  useEffect(() => {
    loadedKeyRef.current = null;
    setAnalysisResult(null);
    setCapturedSignature(null);
    setError(null);
  }, [projectId, isBackendSynced, sourcesSignature]);

  useEffect(() => {
    if (!isBackendSynced || !enabled || loadedKeyRef.current === loadKey) return;

    let active = true;
    void (async () => {
      try {
        const latest = await getLatestAmbiguityAnalysis(projectId);
        if (active) {
          loadedKeyRef.current = loadKey;
          setAnalysisResult(latest);
          setCapturedSignature(latest.is_stale ? "__stale__" : sourcesSignature);
        }
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiClientError && err.statusCode === 404) {
          loadedKeyRef.current = loadKey;
          return;
        }
        setError(
          err instanceof ApiClientError ? err.message : "Unable to load ambiguity analysis."
        );
      }
    })();

    return () => {
      active = false;
    };
  }, [projectId, isBackendSynced, sourcesSignature, enabled, loadKey]);

  const runAnalysis = useCallback(async (): Promise<AmbiguityAnalysisResult | null> => {
    if (!isBackendSynced || inFlightRef.current) return null;

    const expectedKey = loadKey;
    inFlightRef.current = true;
    setIsProcessing(true);
    setError(null);

    try {
      const result = await analyzeProjectAmbiguity(projectId);
      if (activeLoadKeyRef.current !== expectedKey) return null;
      setAnalysisResult(result);
      setCapturedSignature(result.is_stale ? "__stale__" : sourcesSignature);
      return result;
    } catch (err) {
      if (activeLoadKeyRef.current !== expectedKey) return null;
      const message =
        err instanceof ApiClientError
          ? err.message
          : "Ambiguity analysis failed. Your project information has been preserved.";
      setError(message);
      return null;
    } finally {
      inFlightRef.current = false;
      setIsProcessing(false);
    }
  }, [projectId, isBackendSynced, sourcesSignature, loadKey]);

  const isStale = Boolean(
    analysisResult &&
    (analysisResult.is_stale ||
      isExtractionStale ||
      (capturedSignature !== null && capturedSignature !== sourcesSignature) ||
      (extractionResult && extractionResult.run_id !== analysisResult.extraction_run_id))
  );

  return {
    analysisResult,
    isProcessing,
    error,
    isStale,
    refreshAnalysis,
    runAnalysis,
  };
}
