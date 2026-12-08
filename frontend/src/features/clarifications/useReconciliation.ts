import { useCallback, useEffect, useRef, useState } from "react";
import { ApiClientError } from "../../api/client";
import {
  listReconciliationProposals,
  reconcileClarificationQuestion,
  reviewReconciliationProposal,
} from "../../api/projects";
import type {
  ProposalReviewRequest,
  ProposalReviewResult,
  ReconciliationProposalsListResponse,
  ReconciliationRunResult,
} from "../../types/contracts";

export function useReconciliation(options: {
  projectId: string;
  isBackendSynced: boolean;
  sourcesSignature: string;
  enabled?: boolean;
}) {
  const { projectId, isBackendSynced, sourcesSignature, enabled = true } = options;
  const loadedKeyRef = useRef<string | null>(null);
  const loadKey = `${projectId}:${sourcesSignature}`;

  const [reconcileState, setReconcileState] = useState<ReconciliationProposalsListResponse | null>(
    null
  );
  const [reconcilingIds, setReconcilingIds] = useState<Record<string, boolean>>({});
  const [reviewingIds, setReviewingIds] = useState<Record<string, boolean>>({});
  const [reconcileError, setReconcileError] = useState<string | null>(null);

  const reconcilingIdsRef = useRef<Set<string>>(new Set());
  const reviewingIdsRef = useRef<Set<string>>(new Set());
  const activeLoadKeyRef = useRef(loadKey);
  activeLoadKeyRef.current = loadKey;

  const refreshProposals = useCallback(async () => {
    if (!isBackendSynced) return;
    const expectedKey = loadKey;
    try {
      const data = await listReconciliationProposals(projectId);
      if (activeLoadKeyRef.current !== expectedKey) return;
      setReconcileState(data);
      setReconcileError(null);
    } catch (err) {
      if (activeLoadKeyRef.current !== expectedKey) return;
      if (err instanceof ApiClientError && err.statusCode === 404) {
        return;
      }
      setReconcileError(
        err instanceof ApiClientError ? err.message : "Unable to load reconciliation proposals."
      );
    }
  }, [projectId, isBackendSynced, loadKey]);

  useEffect(() => {
    loadedKeyRef.current = null;
    setReconcileState(null);
    setReconcileError(null);
  }, [projectId, isBackendSynced, sourcesSignature]);

  useEffect(() => {
    if (!isBackendSynced || !enabled || loadedKeyRef.current === loadKey) return;
    let active = true;
    void (async () => {
      await refreshProposals();
      if (active) {
        loadedKeyRef.current = loadKey;
      }
    })();
    return () => {
      active = false;
    };
  }, [isBackendSynced, enabled, loadKey, refreshProposals]);

  const reconcileQuestion = useCallback(
    async (
      questionId: string,
      opts?: { response_id?: string; force_reconcile?: boolean }
    ): Promise<ReconciliationRunResult | null> => {
      if (!isBackendSynced || reconcilingIdsRef.current.has(questionId)) return null;
      const expectedKey = loadKey;
      reconcilingIdsRef.current.add(questionId);
      setReconcilingIds((prev) => ({ ...prev, [questionId]: true }));
      setReconcileError(null);
      try {
        const res = await reconcileClarificationQuestion(projectId, questionId, opts);
        if (activeLoadKeyRef.current !== expectedKey) return null;
        await refreshProposals();
        return res;
      } catch (err) {
        if (activeLoadKeyRef.current !== expectedKey) return null;
        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Answer reconciliation failed. Recorded responses remain preserved.";
        setReconcileError(msg);
        throw new Error(msg);
      } finally {
        reconcilingIdsRef.current.delete(questionId);
        setReconcilingIds((prev) => ({ ...prev, [questionId]: false }));
      }
    },
    [projectId, isBackendSynced, loadKey, refreshProposals]
  );

  const submitProposalReview = useCallback(
    async (
      proposalId: string,
      payload: ProposalReviewRequest
    ): Promise<ProposalReviewResult | null> => {
      if (!isBackendSynced || reviewingIdsRef.current.has(proposalId)) return null;
      const expectedKey = loadKey;
      reviewingIdsRef.current.add(proposalId);
      setReviewingIds((prev) => ({ ...prev, [proposalId]: true }));
      try {
        const res = await reviewReconciliationProposal(projectId, proposalId, payload);
        if (activeLoadKeyRef.current !== expectedKey) return null;
        setReconcileState((prev) => {
          if (!prev) return prev;
          const nextDrafts = res.updated_requirement
            ? prev.working_draft_requirements.some(
                (d) => d.requirement_id === res.updated_requirement!.requirement_id
              )
              ? prev.working_draft_requirements.map((d) =>
                  d.requirement_id === res.updated_requirement!.requirement_id
                    ? res.updated_requirement!
                    : d
                )
              : [...prev.working_draft_requirements, res.updated_requirement]
            : prev.working_draft_requirements;
          return {
            ...prev,
            proposals: prev.proposals.map((p) => (p.proposal_id === proposalId ? res.proposal : p)),
            working_draft_requirements: nextDrafts,
            revision_history: res.revision_entry
              ? [...prev.revision_history, res.revision_entry]
              : prev.revision_history,
          };
        });
        return res;
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Failed to review proposal. Original requirements remain preserved.";
        throw new Error(msg);
      } finally {
        reviewingIdsRef.current.delete(proposalId);
        setReviewingIds((prev) => ({ ...prev, [proposalId]: false }));
      }
    },
    [projectId, isBackendSynced, loadKey]
  );

  return {
    reconcileState,
    reconcilingIds,
    reviewingIds,
    reconcileError,
    refreshProposals,
    reconcileQuestion,
    submitProposalReview,
  };
}
