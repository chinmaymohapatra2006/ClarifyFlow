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

  const refreshProposals = useCallback(async () => {
    if (!isBackendSynced) return;
    try {
      const data = await listReconciliationProposals(projectId);
      setReconcileState(data);
    } catch (err) {
      if (err instanceof ApiClientError && err.statusCode === 404) {
        return;
      }
      setReconcileError(
        err instanceof ApiClientError ? err.message : "Unable to load reconciliation proposals."
      );
    }
  }, [projectId, isBackendSynced]);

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
      if (!isBackendSynced || reconcilingIds[questionId]) return null;
      setReconcilingIds((prev) => ({ ...prev, [questionId]: true }));
      setReconcileError(null);
      try {
        const res = await reconcileClarificationQuestion(projectId, questionId, opts);
        await refreshProposals();
        return res;
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Answer reconciliation failed. Recorded responses remain preserved.";
        setReconcileError(msg);
        throw new Error(msg);
      } finally {
        setReconcilingIds((prev) => ({ ...prev, [questionId]: false }));
      }
    },
    [projectId, isBackendSynced, reconcilingIds, refreshProposals]
  );

  const submitProposalReview = useCallback(
    async (
      proposalId: string,
      payload: ProposalReviewRequest
    ): Promise<ProposalReviewResult | null> => {
      if (!isBackendSynced || reviewingIds[proposalId]) return null;
      setReviewingIds((prev) => ({ ...prev, [proposalId]: true }));
      try {
        const res = await reviewReconciliationProposal(projectId, proposalId, payload);
        setReconcileState((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            proposals: prev.proposals.map((p) => (p.proposal_id === proposalId ? res.proposal : p)),
            working_draft_requirements: res.updated_requirement
              ? prev.working_draft_requirements.map((d) =>
                  d.requirement_id === res.updated_requirement!.requirement_id
                    ? res.updated_requirement!
                    : d
                )
              : prev.working_draft_requirements,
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
        setReviewingIds((prev) => ({ ...prev, [proposalId]: false }));
      }
    },
    [projectId, isBackendSynced, reviewingIds]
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
