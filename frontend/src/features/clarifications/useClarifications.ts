import { useCallback, useEffect, useRef, useState } from "react";
import { ApiClientError } from "../../api/client";
import {
  generateProjectClarifications,
  getProjectClarifications,
  submitClarificationResponse,
  updateClarificationQuestion,
} from "../../api/projects";
import type {
  AmbiguityAnalysisResult,
  ClarificationQuestionUpdateRequest,
  ClarificationResponseCreateRequest,
  ClarificationResponseSubmitResult,
  ClarificationRunResult,
} from "../../types/contracts";

export function useClarifications(options: {
  projectId: string;
  isBackendSynced: boolean;
  sourcesSignature: string;
  analysisResult: AmbiguityAnalysisResult | null;
  isAnalysisStale: boolean;
  enabled?: boolean;
}) {
  const {
    projectId,
    isBackendSynced,
    sourcesSignature,
    analysisResult,
    isAnalysisStale,
    enabled = true,
  } = options;
  const loadedKeyRef = useRef<string | null>(null);
  const loadKey = `${projectId}:${sourcesSignature}`;

  const [runResult, setRunResult] = useState<ClarificationRunResult | null>(null);
  const [capturedSignature, setCapturedSignature] = useState<string | null>(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [savingQuestionIds, setSavingQuestionIds] = useState<Record<string, boolean>>({});
  const [error, setError] = useState<string | null>(null);

  const generateInFlightRef = useRef(false);
  const savingIdsRef = useRef<Set<string>>(new Set());
  const activeLoadKeyRef = useRef(loadKey);
  activeLoadKeyRef.current = loadKey;

  const refreshClarifications = useCallback(async (): Promise<ClarificationRunResult | null> => {
    if (!isBackendSynced) return null;
    const expectedKey = loadKey;
    try {
      const latest = await getProjectClarifications(projectId);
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
        err instanceof ApiClientError ? err.message : "Unable to load clarification questions."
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
        const latest = await getProjectClarifications(projectId);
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
          err instanceof ApiClientError ? err.message : "Unable to load clarification questions."
        );
      }
    })();

    return () => {
      active = false;
    };
  }, [projectId, isBackendSynced, sourcesSignature, enabled, loadKey]);

  const generateQuestions = useCallback(
    async (opts?: { max_questions?: number; force_regenerate?: boolean }) => {
      if (!isBackendSynced || generateInFlightRef.current) return null;

      const expectedKey = loadKey;
      generateInFlightRef.current = true;
      setIsGenerating(true);
      setError(null);

      try {
        const result = await generateProjectClarifications(projectId, opts);
        if (activeLoadKeyRef.current !== expectedKey) return null;
        setRunResult(result);
        setCapturedSignature(result.is_stale ? "__stale__" : sourcesSignature);
        return result;
      } catch (err) {
        if (activeLoadKeyRef.current !== expectedKey) return null;
        const message =
          err instanceof ApiClientError
            ? err.message
            : "Question generation failed. Your project information and analyses have been preserved.";
        setError(message);
        return null;
      } finally {
        generateInFlightRef.current = false;
        setIsGenerating(false);
      }
    },
    [projectId, isBackendSynced, sourcesSignature, loadKey]
  );

  const patchQuestion = useCallback(
    async (questionId: string, payload: ClarificationQuestionUpdateRequest) => {
      if (!isBackendSynced || savingIdsRef.current.has(questionId)) return null;

      const expectedKey = loadKey;
      savingIdsRef.current.add(questionId);
      setSavingQuestionIds((prev) => ({ ...prev, [questionId]: true }));
      try {
        const detail = await updateClarificationQuestion(projectId, questionId, payload);
        if (activeLoadKeyRef.current !== expectedKey) return null;
        setRunResult((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            questions: prev.questions.map((q) =>
              q.question_id === questionId ? detail.question : q
            ),
            decisions: detail.decision
              ? prev.decisions.map((d) =>
                  d.related_question_id === questionId ? detail.decision! : d
                )
              : prev.decisions,
          };
        });
        return detail;
      } finally {
        savingIdsRef.current.delete(questionId);
        setSavingQuestionIds((prev) => ({ ...prev, [questionId]: false }));
      }
    },
    [projectId, isBackendSynced, loadKey]
  );

  const recordResponse = useCallback(
    async (
      questionId: string,
      payload: ClarificationResponseCreateRequest
    ): Promise<ClarificationResponseSubmitResult | null> => {
      if (!isBackendSynced || savingIdsRef.current.has(questionId)) return null;

      const expectedKey = loadKey;
      savingIdsRef.current.add(questionId);
      setSavingQuestionIds((prev) => ({ ...prev, [questionId]: true }));
      try {
        const saved = await submitClarificationResponse(projectId, questionId, payload);
        if (activeLoadKeyRef.current !== expectedKey) return null;
        setRunResult((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            questions: prev.questions.map((q) =>
              q.question_id === questionId ? saved.question : q
            ),
            decisions: prev.decisions.map((d) =>
              d.related_question_id === questionId || d.decision_id === saved.decision.decision_id
                ? saved.decision
                : d
            ),
            responses: [...prev.responses, saved.response],
          };
        });
        return saved;
      } finally {
        savingIdsRef.current.delete(questionId);
        setSavingQuestionIds((prev) => ({ ...prev, [questionId]: false }));
      }
    },
    [projectId, isBackendSynced, loadKey]
  );

  const isStale = Boolean(
    runResult &&
    (runResult.is_stale ||
      isAnalysisStale ||
      (capturedSignature !== null && capturedSignature !== sourcesSignature) ||
      (analysisResult && analysisResult.analysis_id !== runResult.analysis_run_id))
  );

  return {
    runResult,
    isGenerating,
    savingQuestionIds,
    error,
    isStale,
    refreshClarifications,
    generateQuestions,
    patchQuestion,
    recordResponse,
  };
}
