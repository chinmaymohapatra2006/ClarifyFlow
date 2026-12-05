"""Storage abstractions (in-memory & Supabase PostgreSQL) for Engine 3 reconciliation."""

from __future__ import annotations

import asyncio
import logging
from copy import deepcopy
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated, Any, Protocol, runtime_checkable

import httpx
from fastapi import Depends

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.db.base import (
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
    RepositoryUnavailableError,
)
from app.schemas.reconciliation import (
    DraftRequirementRevision,
    ReconciliationProposal,
    ReconciliationRunResult,
    ResponseInterpretation,
    WorkingDraftRequirement,
)

logger = logging.getLogger(__name__)


@runtime_checkable
class ReconciliationStore(Protocol):
    """Persistence boundary for response interpretations, proposals, drafts, and revisions."""

    async def save_reconciliation_run(
        self, owner_id: str, run: ReconciliationRunResult
    ) -> ReconciliationRunResult: ...

    async def get_latest_run_for_question(
        self, owner_id: str, project_id: str, question_id: str
    ) -> ReconciliationRunResult | None: ...

    async def list_proposals(
        self, owner_id: str, project_id: str
    ) -> list[ReconciliationProposal]: ...

    async def list_interpretations(
        self, owner_id: str, project_id: str
    ) -> list[ResponseInterpretation]: ...

    async def get_proposal(
        self, owner_id: str, project_id: str, proposal_id: str
    ) -> ReconciliationProposal | None: ...

    async def ensure_working_drafts(
        self, owner_id: str, project_id: str, drafts: list[WorkingDraftRequirement]
    ) -> list[WorkingDraftRequirement]: ...

    async def list_working_drafts(
        self, owner_id: str, project_id: str
    ) -> list[WorkingDraftRequirement]: ...

    async def list_revisions(
        self, owner_id: str, project_id: str
    ) -> list[DraftRequirementRevision]: ...

    async def update_proposal_review(
        self,
        *,
        owner_id: str,
        project_id: str,
        proposal: ReconciliationProposal,
        expected_revision: int,
        updated_draft: WorkingDraftRequirement | None = None,
        expected_draft_revision: int | None = None,
        revision_entry: DraftRequirementRevision | None = None,
    ) -> ReconciliationProposal: ...


def _consume_unobserved_exception(fut: asyncio.Future[ReconciliationRunResult]) -> None:
    if not fut.cancelled():
        fut.exception()


class ReconciliationFlightCoordinator:
    """Process-local single-flight coordinator for concurrent reconciliation calls."""

    def __init__(self) -> None:
        self._in_flight: dict[
            tuple[str, str, str, str], asyncio.Future[ReconciliationRunResult]
        ] = {}

    def get_in_flight(
        self,
        owner_id: str,
        project_id: str,
        question_id: str,
        response_sig: str,
    ) -> asyncio.Future[ReconciliationRunResult] | None:
        key = (owner_id, project_id, question_id, response_sig)
        fut = self._in_flight.get(key)
        if fut is not None and fut.done():
            self._in_flight.pop(key, None)
            return None
        return fut

    def register_in_flight(
        self,
        owner_id: str,
        project_id: str,
        question_id: str,
        response_sig: str,
    ) -> asyncio.Future[ReconciliationRunResult]:
        key = (owner_id, project_id, question_id, response_sig)
        fut: asyncio.Future[ReconciliationRunResult] = asyncio.get_running_loop().create_future()
        fut.add_done_callback(_consume_unobserved_exception)
        self._in_flight[key] = fut
        return fut

    def clear_in_flight(
        self,
        owner_id: str,
        project_id: str,
        question_id: str,
        response_sig: str,
    ) -> None:
        self._in_flight.pop((owner_id, project_id, question_id, response_sig), None)


class InMemoryReconciliationStore:
    """Thread/async-safe session-scoped store for reconciliation runs & draft revisions."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._runs: dict[tuple[str, str], list[ReconciliationRunResult]] = {}
        self._proposals: dict[tuple[str, str], list[ReconciliationProposal]] = {}
        self._drafts: dict[tuple[str, str], dict[str, WorkingDraftRequirement]] = {}
        self._revisions: dict[tuple[str, str], list[DraftRequirementRevision]] = {}

    async def save_reconciliation_run(
        self, owner_id: str, run: ReconciliationRunResult
    ) -> ReconciliationRunResult:
        async with self._lock:
            key = (owner_id, run.project_id)
            stored = deepcopy(run)
            self._runs.setdefault(key, []).append(stored)
            prop_list = self._proposals.setdefault(key, [])
            for p in stored.proposals:
                prop_list.append(deepcopy(p))
            return deepcopy(stored)

    async def get_latest_run_for_question(
        self, owner_id: str, project_id: str, question_id: str
    ) -> ReconciliationRunResult | None:
        async with self._lock:
            runs = self._runs.get((owner_id, project_id), [])
            for item in reversed(runs):
                if item.question_id == question_id:
                    return deepcopy(item)
            return None

    async def list_proposals(
        self, owner_id: str, project_id: str
    ) -> list[ReconciliationProposal]:
        async with self._lock:
            items = self._proposals.get((owner_id, project_id), [])
            return [deepcopy(p) for p in items]

    async def list_interpretations(
        self, owner_id: str, project_id: str
    ) -> list[ResponseInterpretation]:
        async with self._lock:
            runs = self._runs.get((owner_id, project_id), [])
            by_q: dict[str, ResponseInterpretation] = {}
            for run in runs:
                by_q[run.question_id] = run.interpretation
            return [deepcopy(interp) for interp in by_q.values()]

    async def get_proposal(
        self, owner_id: str, project_id: str, proposal_id: str
    ) -> ReconciliationProposal | None:
        async with self._lock:
            for item in self._proposals.get((owner_id, project_id), []):
                if item.proposal_id == proposal_id:
                    return deepcopy(item)
            return None

    async def ensure_working_drafts(
        self, owner_id: str, project_id: str, drafts: list[WorkingDraftRequirement]
    ) -> list[WorkingDraftRequirement]:
        async with self._lock:
            key = (owner_id, project_id)
            bucket = self._drafts.setdefault(key, {})
            for item in drafts:
                if item.requirement_id not in bucket:
                    bucket[item.requirement_id] = deepcopy(item)
            return [deepcopy(d) for d in bucket.values()]

    async def list_working_drafts(
        self, owner_id: str, project_id: str
    ) -> list[WorkingDraftRequirement]:
        async with self._lock:
            bucket = self._drafts.get((owner_id, project_id), {})
            return [deepcopy(d) for d in bucket.values()]

    async def list_revisions(
        self, owner_id: str, project_id: str
    ) -> list[DraftRequirementRevision]:
        async with self._lock:
            return [deepcopy(r) for r in self._revisions.get((owner_id, project_id), [])]

    async def update_proposal_review(
        self,
        *,
        owner_id: str,
        project_id: str,
        proposal: ReconciliationProposal,
        expected_revision: int,
        updated_draft: WorkingDraftRequirement | None = None,
        expected_draft_revision: int | None = None,
        revision_entry: DraftRequirementRevision | None = None,
    ) -> ReconciliationProposal:
        async with self._lock:
            key = (owner_id, project_id)
            proposals = self._proposals.get(key, [])
            idx = next(
                (i for i, p in enumerate(proposals) if p.proposal_id == proposal.proposal_id),
                None,
            )
            if idx is None:
                raise RepositoryNotFoundError(
                    f"Reconciliation proposal '{proposal.proposal_id}' was not found."
                )

            existing = proposals[idx]
            if existing.revision != expected_revision:
                raise RepositoryConflictError(
                    f"Proposal '{proposal.proposal_id}' revision mismatch: "
                    f"expected {expected_revision}, actual {existing.revision}."
                )

            # Check draft concurrency before mutating proposal to keep transition atomic
            if updated_draft is not None:
                drafts = self._drafts.setdefault(key, {})
                curr_draft = drafts.get(updated_draft.requirement_id)
                if curr_draft is None:
                    raise RepositoryNotFoundError(
                        f"Working draft requirement '{updated_draft.requirement_id}' not found."
                    )
                if (
                    expected_draft_revision is not None
                    and curr_draft.revision != expected_draft_revision
                ):
                    raise RepositoryConflictError(
                        f"Requirement '{updated_draft.requirement_id}' revision mismatch: "
                        f"expected {expected_draft_revision}, actual {curr_draft.revision}."
                    )
                drafts[updated_draft.requirement_id] = deepcopy(updated_draft)
                if revision_entry is not None:
                    self._revisions.setdefault(key, []).append(deepcopy(revision_entry))

            stored = deepcopy(proposal)
            proposals[idx] = stored

            # Sync embedded proposal copies inside runs list cleanly
            for r_idx, run in enumerate(self._runs.get(key, [])):
                if any(p.proposal_id == stored.proposal_id for p in run.proposals):
                    new_props = [
                        deepcopy(stored) if p.proposal_id == stored.proposal_id else p
                        for p in run.proposals
                    ]
                    self._runs[key][r_idx] = run.model_copy(update={"proposals": new_props})

            return deepcopy(stored)

    async def clear(self) -> None:
        async with self._lock:
            self._runs.clear()
            self._proposals.clear()
            self._drafts.clear()
            self._revisions.clear()


class SupabaseReconciliationStore:
    """User-scoped Supabase PostgREST reconciliation store enforcing RLS via caller JWT."""

    def __init__(
        self,
        *,
        supabase_url: str,
        publishable_key: str,
        access_token: str,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._rest_url = f"{supabase_url.rstrip('/')}/rest/v1"
        self._headers = {
            "apikey": publishable_key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        self._timeout = timeout_seconds
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._rest_url,
            headers=self._headers,
            timeout=self._timeout,
            transport=self._transport,
        )

    @staticmethod
    def _raise_for_postgrest_error(response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        if response.status_code == 409:
            raise RepositoryConflictError("Conflicting database revision for reconciliation.")
        if response.status_code in {401, 403}:
            raise RepositoryNotFoundError("Reconciliation resource does not exist or inaccessible.")
        logger.warning("Supabase reconciliation store error status=%s", response.status_code)
        raise RepositoryError("Database operation failed.")

    @staticmethod
    def _row_to_proposal(row: dict[str, Any]) -> ReconciliationProposal:
        return ReconciliationProposal(
            proposal_id=row["id"],
            reconciliation_run_id=row["reconciliation_run_id"],
            project_id=row["project_id"],
            response_id=row["response_id"],
            question_id=row["question_id"],
            related_requirement_ids=list(row.get("related_requirement_ids") or []),
            related_issue_ids=list(row.get("related_issue_ids") or []),
            change_type=row["change_type"],
            current_value=row["current_value"],
            proposed_value=row["proposed_value"],
            reason=row["reason"],
            evidence_ids=list(row.get("evidence_ids") or []),
            source_fingerprint=row["source_fingerprint"],
            requirement_revision=int(row.get("requirement_revision", 1)),
            revision=int(row.get("revision", 1)),
            is_stale=bool(row.get("is_stale", False)),
            review_status=row["review_status"],
            reviewed_by=row.get("reviewed_by"),
            review_note=row.get("review_note"),
            reviewed_at=row.get("reviewed_at"),
            applied_to_draft=bool(row.get("applied_to_draft", False)),
            applied_at=row.get("applied_at"),
            approval_state=row.get("approval_state", "not_approved"),
            client_confirmation=row.get("client_confirmation", "unverified"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_draft(row: dict[str, Any]) -> WorkingDraftRequirement:
        return WorkingDraftRequirement(
            requirement_id=row["requirement_id"],
            project_id=row["project_id"],
            title=row["title"],
            original_description=row["original_description"],
            draft_description=row["draft_description"],
            classification=row["classification"],
            scope_type=row["scope_type"],
            decision_owner=row.get("decision_owner", "unassigned"),
            approval_state=row.get("approval_state", "not_approved"),
            review_status=row.get("review_status", "pending_review"),
            revision=int(row.get("revision", 1)),
            evidence_ids=list(row.get("evidence_ids") or []),
            applied_proposal_ids=list(row.get("applied_proposal_ids") or []),
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_revision(row: dict[str, Any]) -> DraftRequirementRevision:
        return DraftRequirementRevision(
            revision_id=row["id"],
            project_id=row["project_id"],
            requirement_id=row["requirement_id"],
            proposal_id=row["proposal_id"],
            response_id=row["response_id"],
            revision=int(row["revision"]),
            previous_description=row["previous_description"],
            updated_description=row["updated_description"],
            previous_classification=row["previous_classification"],
            updated_classification=row["updated_classification"],
            previous_scope_type=row["previous_scope_type"],
            updated_scope_type=row["updated_scope_type"],
            approval_state=row.get("approval_state", "not_approved"),
            applied_by=row["applied_by"],
            applied_at=row["applied_at"],
        )

    async def save_reconciliation_run(
        self, owner_id: str, run: ReconciliationRunResult
    ) -> ReconciliationRunResult:
        run_row = {
            "id": run.reconciliation_run_id,
            "project_id": run.project_id,
            "clarification_run_id": run.clarification_run_id,
            "question_id": run.question_id,
            "response_ids": run.response_ids,
            "analysis_run_id": run.analysis_run_id,
            "source_fingerprint": run.source_fingerprint,
            "is_stale": run.is_stale,
            "provider": str(run.provider),
            "model": run.model,
            "prompt_version": run.prompt_version,
            "fallback_used": run.fallback_used,
            "retry_count": run.retry_count,
            "interpretation": run.interpretation.model_dump(mode="json"),
            "warnings": run.warnings,
            "rejected_proposals": run.rejected_proposals,
            "created_at": run.created_at.isoformat(),
        }
        p_rows = [
            {
                "id": p.proposal_id,
                "reconciliation_run_id": run.reconciliation_run_id,
                "project_id": p.project_id,
                "response_id": p.response_id,
                "question_id": p.question_id,
                "related_requirement_ids": p.related_requirement_ids,
                "related_issue_ids": p.related_issue_ids,
                "change_type": p.change_type,
                "current_value": p.current_value,
                "proposed_value": p.proposed_value,
                "reason": p.reason,
                "evidence_ids": p.evidence_ids,
                "source_fingerprint": p.source_fingerprint,
                "requirement_revision": p.requirement_revision,
                "revision": p.revision,
                "is_stale": p.is_stale,
                "review_status": p.review_status,
                "reviewed_by": p.reviewed_by,
                "review_note": p.review_note,
                "reviewed_at": p.reviewed_at.isoformat() if p.reviewed_at else None,
                "applied_to_draft": p.applied_to_draft,
                "applied_at": p.applied_at.isoformat() if p.applied_at else None,
                "approval_state": str(p.approval_state),
                "client_confirmation": str(p.client_confirmation),
                "created_at": p.created_at.isoformat(),
                "updated_at": p.updated_at.isoformat(),
            }
            for p in run.proposals
        ]
        try:
            async with self._client() as client:
                r_res = await client.post(
                    "/reconciliation_runs",
                    headers={"Prefer": "return=minimal"},
                    json=run_row,
                )
                self._raise_for_postgrest_error(r_res)
                if p_rows:
                    try:
                        p_res = await client.post(
                            "/reconciliation_proposals",
                            headers={"Prefer": "return=minimal"},
                            json=p_rows,
                        )
                        self._raise_for_postgrest_error(p_res)
                    except Exception:
                        try:
                            await client.delete(
                                "/reconciliation_runs",
                                params={
                                    "id": f"eq.{run.reconciliation_run_id}",
                                    "project_id": f"eq.{run.project_id}",
                                },
                            )
                        except Exception:
                            pass
                        raise
                return deepcopy(run)
        except httpx.HTTPError as exc:
            logger.warning("Supabase save reconciliation run error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def get_latest_run_for_question(
        self, owner_id: str, project_id: str, question_id: str
    ) -> ReconciliationRunResult | None:
        try:
            async with self._client() as client:
                r_res = await client.get(
                    "/reconciliation_runs",
                    params={
                        "project_id": f"eq.{project_id}",
                        "question_id": f"eq.{question_id}",
                        "order": "created_at.desc",
                        "limit": "1",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(r_res)
                rows = r_res.json()
                if not rows:
                    return None
                row = rows[0]
                p_res = await client.get(
                    "/reconciliation_proposals",
                    params={
                        "reconciliation_run_id": f"eq.{row['id']}",
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(p_res)
                return ReconciliationRunResult(
                    reconciliation_run_id=row["id"],
                    project_id=row["project_id"],
                    question_id=row["question_id"],
                    response_ids=list(row.get("response_ids") or []),
                    clarification_run_id=row["clarification_run_id"],
                    analysis_run_id=row["analysis_run_id"],
                    source_fingerprint=row["source_fingerprint"],
                    is_stale=bool(row.get("is_stale", False)),
                    provider=row["provider"],
                    model=row["model"],
                    prompt_version=row["prompt_version"],
                    fallback_used=bool(row.get("fallback_used", False)),
                    retry_count=int(row.get("retry_count", 0)),
                    interpretation=ResponseInterpretation.model_validate(row["interpretation"]),
                    proposals=[self._row_to_proposal(pr) for pr in p_res.json()],
                    warnings=list(row.get("warnings") or []),
                    rejected_proposals=list(row.get("rejected_proposals") or []),
                    storage_mode="supabase",
                    storage_notice=(
                        "Persisted in Supabase PostgreSQL with project-owner Row Level Security."
                    ),
                    created_at=row["created_at"],
                )
        except httpx.HTTPError as exc:
            logger.warning("Supabase get reconciliation run error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def list_proposals(
        self, owner_id: str, project_id: str
    ) -> list[ReconciliationProposal]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/reconciliation_proposals",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res)
                return [self._row_to_proposal(r) for r in res.json()]
        except httpx.HTTPError as exc:
            logger.warning("Supabase list proposals error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def list_interpretations(
        self, owner_id: str, project_id: str
    ) -> list[ResponseInterpretation]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/reconciliation_runs",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.asc",
                        "select": "question_id,interpretation",
                    },
                )
                self._raise_for_postgrest_error(res)
                by_q: dict[str, ResponseInterpretation] = {}
                for row in res.json():
                    by_q[row["question_id"]] = ResponseInterpretation.model_validate(
                        row["interpretation"]
                    )
                return list(by_q.values())
        except httpx.HTTPError as exc:
            logger.warning("Supabase list interpretations error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def get_proposal(
        self, owner_id: str, project_id: str, proposal_id: str
    ) -> ReconciliationProposal | None:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/reconciliation_proposals",
                    params={
                        "project_id": f"eq.{project_id}",
                        "id": f"eq.{proposal_id}",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res)
                rows = res.json()
                return self._row_to_proposal(rows[0]) if rows else None
        except httpx.HTTPError as exc:
            logger.warning("Supabase get proposal error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def ensure_working_drafts(
        self, owner_id: str, project_id: str, drafts: list[WorkingDraftRequirement]
    ) -> list[WorkingDraftRequirement]:
        if not drafts:
            return await self.list_working_drafts(owner_id, project_id)
        rows = [
            {
                "project_id": d.project_id,
                "requirement_id": d.requirement_id,
                "title": d.title,
                "original_description": d.original_description,
                "draft_description": d.draft_description,
                "classification": str(d.classification),
                "scope_type": str(d.scope_type),
                "decision_owner": str(d.decision_owner),
                "approval_state": str(d.approval_state),
                "review_status": str(d.review_status),
                "revision": d.revision,
                "evidence_ids": d.evidence_ids,
                "applied_proposal_ids": d.applied_proposal_ids,
                "updated_at": d.updated_at.isoformat(),
            }
            for d in drafts
        ]
        try:
            async with self._client() as client:
                res = await client.post(
                    "/working_draft_requirements",
                    params={"on_conflict": "project_id,requirement_id"},
                    headers={"Prefer": "resolution=ignore-duplicates,return=minimal"},
                    json=rows,
                )
                self._raise_for_postgrest_error(res)
        except httpx.HTTPError as exc:
            logger.warning("Supabase ensure drafts error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc
        return await self.list_working_drafts(owner_id, project_id)

    async def list_working_drafts(
        self, owner_id: str, project_id: str
    ) -> list[WorkingDraftRequirement]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/working_draft_requirements",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "requirement_id.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res)
                return [self._row_to_draft(r) for r in res.json()]
        except httpx.HTTPError as exc:
            logger.warning("Supabase list drafts error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def list_revisions(
        self, owner_id: str, project_id: str
    ) -> list[DraftRequirementRevision]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/draft_requirement_revisions",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "applied_at.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res)
                return [self._row_to_revision(r) for r in res.json()]
        except httpx.HTTPError as exc:
            logger.warning("Supabase list revisions error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def update_proposal_review(
        self,
        *,
        owner_id: str,
        project_id: str,
        proposal: ReconciliationProposal,
        expected_revision: int,
        updated_draft: WorkingDraftRequirement | None = None,
        expected_draft_revision: int | None = None,
        revision_entry: DraftRequirementRevision | None = None,
    ) -> ReconciliationProposal:
        now_iso = datetime.now(UTC).isoformat()
        try:
            async with self._client() as client:
                if updated_draft is not None:
                    d_params: dict[str, str] = {
                        "project_id": f"eq.{project_id}",
                        "requirement_id": f"eq.{updated_draft.requirement_id}",
                    }
                    if expected_draft_revision is not None:
                        d_params["revision"] = f"eq.{expected_draft_revision}"
                    d_res = await client.patch(
                        "/working_draft_requirements",
                        params=d_params,
                        headers={"Prefer": "return=representation"},
                        json={
                            "draft_description": updated_draft.draft_description,
                            "classification": str(updated_draft.classification),
                            "scope_type": str(updated_draft.scope_type),
                            "decision_owner": str(updated_draft.decision_owner),
                            "review_status": str(updated_draft.review_status),
                            "approval_state": str(updated_draft.approval_state),
                            "revision": updated_draft.revision,
                            "applied_proposal_ids": updated_draft.applied_proposal_ids,
                            "updated_at": updated_draft.updated_at.isoformat(),
                        },
                    )
                    self._raise_for_postgrest_error(d_res)
                    if not d_res.json():
                        raise RepositoryConflictError(
                            "Requirement draft changed concurrently. Refresh and retry."
                        )

                    if revision_entry is not None:
                        rev_res = await client.post(
                            "/draft_requirement_revisions",
                            headers={"Prefer": "return=minimal"},
                            json={
                                "id": revision_entry.revision_id,
                                "project_id": project_id,
                                "requirement_id": revision_entry.requirement_id,
                                "proposal_id": revision_entry.proposal_id,
                                "response_id": revision_entry.response_id,
                                "revision": revision_entry.revision,
                                "previous_description": revision_entry.previous_description,
                                "updated_description": revision_entry.updated_description,
                                "previous_classification": str(
                                    revision_entry.previous_classification
                                ),
                                "updated_classification": str(
                                    revision_entry.updated_classification
                                ),
                                "previous_scope_type": str(revision_entry.previous_scope_type),
                                "updated_scope_type": str(revision_entry.updated_scope_type),
                                "approval_state": str(revision_entry.approval_state),
                                "applied_by": revision_entry.applied_by,
                                "applied_at": revision_entry.applied_at.isoformat(),
                            },
                        )
                        self._raise_for_postgrest_error(rev_res)

                p_res = await client.patch(
                    "/reconciliation_proposals",
                    params={
                        "project_id": f"eq.{project_id}",
                        "id": f"eq.{proposal.proposal_id}",
                        "revision": f"eq.{expected_revision}",
                    },
                    headers={"Prefer": "return=representation"},
                    json={
                        "review_status": proposal.review_status,
                        "reviewed_by": proposal.reviewed_by,
                        "review_note": proposal.review_note,
                        "reviewed_at": (
                            proposal.reviewed_at.isoformat() if proposal.reviewed_at else None
                        ),
                        "applied_to_draft": proposal.applied_to_draft,
                        "applied_at": (
                            proposal.applied_at.isoformat() if proposal.applied_at else None
                        ),
                        "revision": proposal.revision,
                        "updated_at": now_iso,
                    },
                )
                self._raise_for_postgrest_error(p_res)
                rows = p_res.json()
                if not rows:
                    raise RepositoryConflictError(
                        "Reconciliation proposal changed concurrently. Refresh and retry."
                    )
                return self._row_to_proposal(rows[0])
        except httpx.HTTPError as exc:
            logger.warning("Supabase update proposal error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc


@lru_cache
def get_in_memory_reconciliation_store() -> InMemoryReconciliationStore:
    return InMemoryReconciliationStore()


@lru_cache
def get_reconciliation_flight_coordinator() -> ReconciliationFlightCoordinator:
    return ReconciliationFlightCoordinator()


def get_reconciliation_store(
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ReconciliationStore:
    """Return memory or RLS-enforced Supabase reconciliation store."""
    if settings.storage_backend == "memory":
        return get_in_memory_reconciliation_store()

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise RuntimeError("Supabase persistence configuration is incomplete.")

    return SupabaseReconciliationStore(
        supabase_url=settings.supabase_url,
        publishable_key=settings.supabase_publishable_key,
        access_token=current_user.access_token,
        timeout_seconds=settings.supabase_timeout_seconds,
    )
