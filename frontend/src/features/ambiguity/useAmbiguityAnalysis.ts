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
}) {
  const {
    projectId,
    isBackendSynced,
    sourcesSignature,
    extractionResult,
    isExtractionStale,
  } = options;

  const [analysisResult, setAnalysisResult] = useState<AmbiguityAnalysisResult | null>(null);
  const [capturedSignature, setCapturedSignature] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const inFlightRef = useRef(false);

  useEffect(() => {
    setAnalysisResult(null);
    setCapturedSignature(null);
    setError(null);

    if (!isBackendSynced) return;

    let active = true;
    void (async () => {
      try {
        const latest = await getLatestAmbiguityAnalysis(projectId);
        if (active) {
          setAnalysisResult(latest);
          setCapturedSignature(latest.is_stale ? "__stale__" : sourcesSignature);
        }
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiClientError && err.statusCode === 404) {
          return;
        }
      }
    })();

    return () => {
      active = false;
    };
  }, [projectId, isBackendSynced, sourcesSignature]);

  const runAnalysis = useCallback(async (): Promise<AmbiguityAnalysisResult | null> => {
    if (!isBackendSynced || inFlightRef.current) return null;

    inFlightRef.current = true;
    setIsProcessing(true);
    setError(null);

    try {
      const result = await analyzeProjectAmbiguity(projectId);
      setAnalysisResult(result);
      setCapturedSignature(result.is_stale ? "__stale__" : sourcesSignature);
      return result;
    } catch (err) {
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
  }, [projectId, isBackendSynced, sourcesSignature]);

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
    runAnalysis,
  };
}
