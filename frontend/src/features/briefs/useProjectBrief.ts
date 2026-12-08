import { useCallback, useEffect, useRef, useState } from "react";
import { ApiClientError } from "../../api/client";
import {
  compareBriefVersions,
  generateProjectBrief,
  listProjectBriefs,
  updateProjectBrief,
} from "../../api/projects";
import type {
  BriefGenerateRequest,
  BriefListResponse,
  BriefUpdateRequest,
  BriefVersionComparison,
  ProjectBrief,
} from "../../types/contracts";

export function useProjectBrief(options: {
  projectId: string;
  isBackendSynced: boolean;
  sourcesSignature: string;
  enabled?: boolean;
}) {
  const { projectId, isBackendSynced, sourcesSignature, enabled = true } = options;
  const loadedKeyRef = useRef<string | null>(null);
  const loadKey = `${projectId}:${sourcesSignature}`;

  const [briefList, setBriefList] = useState<BriefListResponse | null>(null);
  const [selectedBriefId, setSelectedBriefId] = useState<string | null>(null);
  const [comparison, setComparison] = useState<BriefVersionComparison | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isComparing, setIsComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [compareError, setCompareError] = useState<string | null>(null);

  const activeLoadKeyRef = useRef(loadKey);
  activeLoadKeyRef.current = loadKey;

  const refreshBriefs = useCallback(async (): Promise<boolean> => {
    if (!isBackendSynced) return false;
    const expectedKey = loadKey;
    setIsLoading(true);
    setError(null);
    try {
      const data = await listProjectBriefs(projectId);
      if (activeLoadKeyRef.current !== expectedKey) return false;
      setBriefList(data);
      setSelectedBriefId((prev) => {
        if (prev && data.items.some((b) => b.brief_id === prev)) return prev;
        return data.latest_brief?.brief_id ?? data.items[0]?.brief_id ?? null;
      });
      return true;
    } catch (err) {
      if (activeLoadKeyRef.current !== expectedKey) return false;
      if (err instanceof ApiClientError && err.statusCode === 404) {
        return true;
      }
      setError(err instanceof ApiClientError ? err.message : "Unable to load project briefs.");
      return false;
    } finally {
      if (activeLoadKeyRef.current === expectedKey) {
        setIsLoading(false);
      }
    }
  }, [projectId, isBackendSynced, loadKey]);

  useEffect(() => {
    loadedKeyRef.current = null;
    setBriefList(null);
    setSelectedBriefId(null);
    setComparison(null);
    setError(null);
    setCompareError(null);
  }, [projectId, isBackendSynced, sourcesSignature]);

  useEffect(() => {
    if (!isBackendSynced || !enabled || loadedKeyRef.current === loadKey) return;
    let active = true;
    void (async () => {
      const ok = await refreshBriefs();
      if (active && ok) {
        loadedKeyRef.current = loadKey;
      }
    })();
    return () => {
      active = false;
    };
  }, [isBackendSynced, enabled, loadKey, refreshBriefs]);

  const activeBrief: ProjectBrief | null =
    briefList?.items.find((b) => b.brief_id === selectedBriefId) ?? briefList?.latest_brief ?? null;

  const generate = useCallback(
    async (opts?: BriefGenerateRequest): Promise<ProjectBrief | null> => {
      if (!isBackendSynced || isGenerating) return null;
      const expectedKey = loadKey;
      setIsGenerating(true);
      setError(null);
      try {
        const created = await generateProjectBrief(projectId, opts);
        if (activeLoadKeyRef.current !== expectedKey) return null;
        await refreshBriefs();
        if (activeLoadKeyRef.current === expectedKey) {
          setSelectedBriefId(created.brief_id ?? null);
        }
        return created;
      } catch (err) {
        if (activeLoadKeyRef.current !== expectedKey) return null;
        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Brief generation failed. Existing drafts and sources remain preserved.";
        setError(msg);
        return null;
      } finally {
        setIsGenerating(false);
      }
    },
    [projectId, isBackendSynced, isGenerating, loadKey, refreshBriefs]
  );

  const saveEdits = useCallback(
    async (briefId: string, payload: BriefUpdateRequest): Promise<ProjectBrief> => {
      if (!isBackendSynced) {
        throw new Error("Save the project to the backend before saving brief edits.");
      }
      if (isSaving) {
        throw new Error("A brief update is already in progress.");
      }
      setIsSaving(true);
      try {
        const updated = await updateProjectBrief(projectId, briefId, payload);
        setBriefList((prev) => {
          if (!prev) return prev;
          const nextItems = prev.items.map((item) =>
            item.brief_id === updated.brief_id ? updated : item
          );
          const nextLatest =
            prev.latest_brief?.brief_id === updated.brief_id ? updated : prev.latest_brief;
          return {
            ...prev,
            latest_brief: nextLatest,
            items: nextItems,
          };
        });
        return updated;
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : err instanceof Error
              ? err.message
              : "Failed to save brief changes.";
        throw new Error(msg);
      } finally {
        setIsSaving(false);
      }
    },
    [projectId, isBackendSynced, isSaving]
  );

  const compareVersions = useCallback(
    async (baseVersion: number, targetVersion: number): Promise<BriefVersionComparison | null> => {
      if (!isBackendSynced || isComparing) return null;
      setIsComparing(true);
      setCompareError(null);
      try {
        const result = await compareBriefVersions(projectId, baseVersion, targetVersion);
        setComparison(result);
        return result;
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Unable to compare selected brief versions.";
        setCompareError(msg);
        return null;
      } finally {
        setIsComparing(false);
      }
    },
    [projectId, isBackendSynced, isComparing]
  );

  const clearComparison = useCallback(() => {
    setComparison(null);
    setCompareError(null);
  }, []);

  return {
    briefList,
    activeBrief,
    selectedBriefId,
    setSelectedBriefId,
    comparison,
    isLoading,
    isGenerating,
    isSaving,
    isComparing,
    error,
    compareError,
    isStale: Boolean(activeBrief?.is_stale),
    refreshBriefs,
    generate,
    saveEdits,
    compareVersions,
    clearComparison,
  };
}
