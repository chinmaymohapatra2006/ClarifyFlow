"""Storage abstractions (in-memory & Supabase PostgreSQL) for Engine 3 clarifications."""

from __future__ import annotations

import asyncio
import logging
from copy import deepcopy
from datetime import datetime
from functools import lru_cache
from typing import Annotated, Any, Protocol, runtime_checkable

import httpx
from fastapi import Depends

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.http_clients import open_supabase_rest_client
from app.db.base import (
    RepositoryConflictError,
    RepositoryNotFoundError,
    RepositoryUnavailableError,
    raise_for_postgrest_error,
)
from app.schemas.clarification import ClarificationQuestion, ClarificationRunResult
from app.schemas.decision import ClarificationResponse, DecisionRecord

logger = logging.getLogger(__name__)

MAX_CLARIFICATION_HISTORY_PER_PROJECT = 10


@runtime_checkable
class ClarificationStore(Protocol):
    """Persistence boundary for Engine 3 clarification runs, questions, decisions, responses."""

    async def save_run(self, owner_id: str, run: ClarificationRunResult) -> ClarificationRunResult:
        ...

    async def get_latest_run(
        self, owner_id: str, project_id: str
    ) -> ClarificationRunResult | None:
        ...

    async def update_question_and_decision(
        self,
        *,
        owner_id: str,
        project_id: str,
        clarification_run_id: str,
        question: ClarificationQuestion,
        decision: DecisionRecord,
        expected_updated_at: datetime | None = None,
    ) -> None:
        ...

    async def append_response_and_update(
        self,
        *,
        owner_id: str,
        project_id: str,
        clarification_run_id: str,
        response: ClarificationResponse,
        question: ClarificationQuestion,
        decision: DecisionRecord,
        expected_updated_at: datetime | None = None,
    ) -> None:
        ...


def _consume_unobserved_exception(fut: asyncio.Future[ClarificationRunResult]) -> None:
    if not fut.cancelled():
        fut.exception()


class ClarificationFlightCoordinator:
    """Process-local single-flight deduplicator for concurrent Engine 3 runs."""

    def __init__(self) -> None:
        self._in_flight: dict[
            tuple[str, str, str, str], asyncio.Future[ClarificationRunResult]
        ] = {}

    def get_in_flight(
        self,
        owner_id: str,
        project_id: str,
        analysis_run_id: str,
        source_fingerprint: str,
    ) -> asyncio.Future[ClarificationRunResult] | None:
        key = (owner_id, project_id, analysis_run_id, source_fingerprint)
        fut = self._in_flight.get(key)
        if fut is not None and fut.done():
            self._in_flight.pop(key, None)
            return None
        return fut

    def register_in_flight(
        self,
        owner_id: str,
        project_id: str,
        analysis_run_id: str,
        source_fingerprint: str,
    ) -> asyncio.Future[ClarificationRunResult]:
        key = (owner_id, project_id, analysis_run_id, source_fingerprint)
        fut: asyncio.Future[ClarificationRunResult] = asyncio.get_running_loop().create_future()
        fut.add_done_callback(_consume_unobserved_exception)
        self._in_flight[key] = fut
        return fut

    def clear_in_flight(
        self,
        owner_id: str,
        project_id: str,
        analysis_run_id: str,
        source_fingerprint: str,
    ) -> None:
        self._in_flight.pop((owner_id, project_id, analysis_run_id, source_fingerprint), None)


class InMemoryClarificationStore:
    """Session-scoped in-memory Engine 3 store for local development and isolated tests."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._runs: dict[tuple[str, str], list[ClarificationRunResult]] = {}

    async def save_run(self, owner_id: str, run: ClarificationRunResult) -> ClarificationRunResult:
        async with self._lock:
            key = (owner_id, run.project_id)
            history = self._runs.setdefault(key, [])
            stored = deepcopy(run)
            history.append(stored)
            if len(history) > MAX_CLARIFICATION_HISTORY_PER_PROJECT:
                del history[:-MAX_CLARIFICATION_HISTORY_PER_PROJECT]
            return deepcopy(stored)

    async def get_latest_run(
        self, owner_id: str, project_id: str
    ) -> ClarificationRunResult | None:
        async with self._lock:
            history = self._runs.get((owner_id, project_id))
            if not history:
                return None
            return deepcopy(history[-1])

    async def update_question_and_decision(
        self,
        *,
        owner_id: str,
        project_id: str,
        clarification_run_id: str,
        question: ClarificationQuestion,
        decision: DecisionRecord,
        expected_updated_at: datetime | None = None,
    ) -> None:
        async with self._lock:
            history = self._runs.get((owner_id, project_id), [])
            for idx, run in enumerate(history):
                if run.clarification_run_id != clarification_run_id:
                    continue
                current_q = next(
                    (q for q in run.questions if q.question_id == question.question_id),
                    None,
                )
                if current_q is None:
                    raise RepositoryNotFoundError(
                        f"Question '{question.question_id}' not found."
                    )
                if (
                    expected_updated_at is not None
                    and current_q.updated_at != expected_updated_at
                ):
                    raise RepositoryConflictError(
                        f"Question '{question.question_id}' was modified concurrently."
                    )
                new_questions = [
                    deepcopy(question) if q.question_id == question.question_id else q
                    for q in run.questions
                ]
                new_decisions = [
                    deepcopy(decision)
                    if (
                        d.decision_id == decision.decision_id
                        or d.related_question_id == question.question_id
                    )
                    else d
                    for d in run.decisions
                ]
                history[idx] = run.model_copy(
                    update={
                        "questions": new_questions,
                        "decisions": new_decisions,
                        "updated_at": question.updated_at or run.updated_at,
                    }
                )
                return
            raise RepositoryNotFoundError(
                f"Clarification run '{clarification_run_id}' not found."
            )

    async def append_response_and_update(
        self,
        *,
        owner_id: str,
        project_id: str,
        clarification_run_id: str,
        response: ClarificationResponse,
        question: ClarificationQuestion,
        decision: DecisionRecord,
        expected_updated_at: datetime | None = None,
    ) -> None:
        async with self._lock:
            history = self._runs.get((owner_id, project_id), [])
            for idx, run in enumerate(history):
                if run.clarification_run_id != clarification_run_id:
                    continue
                current_q = next(
                    (q for q in run.questions if q.question_id == question.question_id),
                    None,
                )
                if current_q is None:
                    raise RepositoryNotFoundError(
                        f"Question '{question.question_id}' not found."
                    )
                if (
                    expected_updated_at is not None
                    and current_q.updated_at != expected_updated_at
                ):
                    raise RepositoryConflictError(
                        f"Question '{question.question_id}' was modified concurrently."
                    )
                new_questions = [
                    deepcopy(question) if q.question_id == question.question_id else q
                    for q in run.questions
                ]
                new_decisions = [
                    deepcopy(decision)
                    if (
                        d.decision_id == decision.decision_id
                        or d.related_question_id == question.question_id
                    )
                    else d
                    for d in run.decisions
                ]
                history[idx] = run.model_copy(
                    update={
                        "questions": new_questions,
                        "decisions": new_decisions,
                        "responses": [*run.responses, deepcopy(response)],
                        "updated_at": response.responded_at,
                    }
                )
                return
            raise RepositoryNotFoundError(
                f"Clarification run '{clarification_run_id}' not found."
            )

    async def clear(self) -> None:
        async with self._lock:
            self._runs.clear()


class SupabaseClarificationStore:
    """User-scoped Supabase PostgREST Engine 3 adapter enforcing PostgreSQL RLS via caller JWT."""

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

    def _client(self):  # type: ignore[no-untyped-def]
        return open_supabase_rest_client(
            rest_url=self._rest_url,
            headers=self._headers,
            timeout_seconds=self._timeout,
            transport=self._transport,
        )

    @staticmethod
    def _raise_for_postgrest_error(response: httpx.Response) -> None:
        raise_for_postgrest_error(response, resource="clarification")

    @staticmethod
    def _row_to_question(row: dict[str, Any]) -> ClarificationQuestion:
        return ClarificationQuestion(
            question_id=row["id"],
            project_id=row["project_id"],
            analysis_run_id=row["analysis_run_id"],
            related_requirement_id=row["related_requirement_id"],
            related_requirement_ids=list(row.get("related_requirement_ids") or []),
            related_issue_ids=list(row.get("related_issue_ids") or []),
            source_ids=list(row.get("source_ids") or []),
            evidence_ids=list(row.get("evidence_ids") or []),
            question_text=row["question_text"],
            original_question_text=row.get("original_question_text"),
            reason=row.get("reason", ""),
            priority=row["priority"],
            priority_reason=row.get("priority_reason", ""),
            question_type=row["question_type"],
            question_group=row["question_group"],
            answer_type=row["answer_type"],
            decision_ownership_options=list(row.get("decision_ownership_options") or []),
            status=row["status"],
            review_status=row["review_status"],
            ready_to_share=bool(row.get("ready_to_share", False)),
            selected_decision_option=row.get("selected_decision_option"),
            decision_owner=row.get("decision_owner", "unassigned"),
            developer_can_recommend=bool(row.get("developer_can_recommend", False)),
            proposal_text=row.get("proposal_text"),
            approval_state=row.get("approval_state", "not_approved"),
            client_confirmation=row.get("client_confirmation", "unverified"),
            latest_response_summary=row.get("latest_response_summary"),
            response_count=int(row.get("response_count", 0)),
            answer_completeness=row.get("answer_completeness"),
            follow_up_suggestions=list(row.get("follow_up_suggestions") or []),
            linked_reconciliation_id=row.get("linked_reconciliation_id"),
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
        )

    @staticmethod
    def _row_to_decision(row: dict[str, Any]) -> DecisionRecord:
        return DecisionRecord(
            decision_id=row["id"],
            project_id=row["project_id"],
            related_question_id=row["related_question_id"],
            requirement_id=row["requirement_id"],
            decision_owner=row["decision_owner"],
            decision_status=row.get("decision_status", "unresolved"),
            selected_option=row.get("selected_option"),
            proposed_solution=row.get("proposed_solution"),
            recorded_response=row.get("recorded_response"),
            recorded_by=row.get("recorded_by"),
            response_source_type=row.get("response_source_type"),
            client_confirmation=row.get("client_confirmation", "unverified"),
            approval_state=row.get("approval_state", "not_approved"),
            origin_of_decision=row.get("origin_of_decision", "ai_proposed"),
            review_status=row.get("review_status", "pending_review"),
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
        )

    @staticmethod
    def _row_to_response(row: dict[str, Any]) -> ClarificationResponse:
        return ClarificationResponse(
            response_id=row["id"],
            question_id=row["question_id"],
            project_id=row["project_id"],
            related_requirement_id=row["related_requirement_id"],
            answer_type=row["answer_type"],
            decision_option=row.get("decision_option"),
            decision_owner=row.get("decision_owner", "unassigned"),
            response_text=row.get("response_text"),
            explanatory_note=row.get("explanatory_note"),
            proposal_text=row.get("proposal_text"),
            selected_option=row.get("selected_option"),
            responded_by=row["responded_by"],
            response_source_type=row["response_source_type"],
            provided_by_client_directly=bool(row.get("provided_by_client_directly", False)),
            client_confirmation=row.get("client_confirmation", "unverified"),
            approval_state=row.get("approval_state", "not_approved"),
            responded_at=row["responded_at"],
            creates_conflict=bool(row.get("creates_conflict", False)),
            conflict_summary=row.get("conflict_summary"),
        )

    async def save_run(self, owner_id: str, run: ClarificationRunResult) -> ClarificationRunResult:
        run_row = {
            "id": run.clarification_run_id,
            "project_id": run.project_id,
            "analysis_run_id": run.analysis_run_id,
            "extraction_run_id": run.extraction_run_id,
            "project_category": run.project_category,
            "generation_status": run.generation_status,
            "source_fingerprint": run.source_fingerprint,
            "source_revisions": run.source_revisions,
            "is_stale": run.is_stale,
            "provider": str(run.provider),
            "model": run.model,
            "prompt_version": run.prompt_version,
            "fallback_used": run.fallback_used,
            "retry_count": run.retry_count,
            "max_questions_limit": run.max_questions_limit,
            "total_unresolved_issues": run.total_unresolved_issues,
            "deferred_issue_ids": run.deferred_issue_ids,
            "remaining_unresolved_issue_ids": run.remaining_unresolved_issue_ids,
            "warnings": run.warnings,
            "rejected_questions": run.rejected_questions,
            "created_at": run.created_at.isoformat(),
            "updated_at": run.updated_at.isoformat(),
        }
        q_rows = [
            {
                "id": q.question_id,
                "clarification_run_id": run.clarification_run_id,
                "project_id": run.project_id,
                "analysis_run_id": q.analysis_run_id,
                "related_requirement_id": q.related_requirement_id,
                "related_requirement_ids": q.related_requirement_ids,
                "related_issue_ids": q.related_issue_ids,
                "source_ids": q.source_ids,
                "evidence_ids": q.evidence_ids,
                "question_text": q.question_text,
                "original_question_text": q.original_question_text,
                "reason": q.reason,
                "priority": str(q.priority),
                "priority_reason": q.priority_reason,
                "question_type": str(q.question_type),
                "question_group": q.question_group,
                "answer_type": str(q.answer_type),
                "decision_ownership_options": q.decision_ownership_options,
                "status": str(q.status),
                "review_status": str(q.review_status),
                "ready_to_share": q.ready_to_share,
                "selected_decision_option": (
                    str(q.selected_decision_option) if q.selected_decision_option else None
                ),
                "decision_owner": str(q.decision_owner),
                "developer_can_recommend": q.developer_can_recommend,
                "proposal_text": q.proposal_text,
                "approval_state": str(q.approval_state),
                "client_confirmation": str(q.client_confirmation),
                "latest_response_summary": q.latest_response_summary,
                "response_count": q.response_count,
                "answer_completeness": q.answer_completeness,
                "follow_up_suggestions": q.follow_up_suggestions,
                "linked_reconciliation_id": q.linked_reconciliation_id,
                "created_at": (q.created_at or run.created_at).isoformat(),
                "updated_at": (q.updated_at or run.updated_at).isoformat(),
            }
            for q in run.questions
        ]
        d_rows = [
            {
                "id": d.decision_id,
                "clarification_run_id": run.clarification_run_id,
                "project_id": run.project_id,
                "related_question_id": d.related_question_id or "",
                "requirement_id": d.requirement_id,
                "decision_owner": str(d.decision_owner),
                "decision_status": d.decision_status,
                "selected_option": str(d.selected_option) if d.selected_option else None,
                "proposed_solution": d.proposed_solution,
                "recorded_response": d.recorded_response,
                "recorded_by": d.recorded_by,
                "response_source_type": (
                    str(d.response_source_type) if d.response_source_type else None
                ),
                "origin_of_decision": str(d.origin_of_decision),
                "review_status": str(d.review_status),
                "client_confirmation": str(d.client_confirmation),
                "approval_state": str(d.approval_state),
                "created_at": (d.created_at or run.created_at).isoformat(),
                "updated_at": (d.updated_at or run.updated_at).isoformat(),
            }
            for d in run.decisions
        ]
        try:
            async with self._client() as client:
                r_res = await client.post(
                    "/clarification_runs",
                    headers={"Prefer": "return=minimal"},
                    json=run_row,
                )
                self._raise_for_postgrest_error(r_res)
                try:
                    if q_rows:
                        q_res = await client.post(
                            "/clarification_questions",
                            headers={"Prefer": "return=minimal"},
                            json=q_rows,
                        )
                        self._raise_for_postgrest_error(q_res)
                    if d_rows:
                        d_res = await client.post(
                            "/decision_records",
                            headers={"Prefer": "return=minimal"},
                            json=d_rows,
                        )
                        self._raise_for_postgrest_error(d_res)
                except Exception:
                    try:
                        await client.delete(
                            "/clarification_runs",
                            params={
                                "id": f"eq.{run.clarification_run_id}",
                                "project_id": f"eq.{run.project_id}",
                            },
                        )
                    except Exception:
                        pass
                    raise
                return deepcopy(run)
        except httpx.HTTPError as exc:
            logger.warning("Supabase save clarification run network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def get_latest_run(
        self, owner_id: str, project_id: str
    ) -> ClarificationRunResult | None:
        try:
            async with self._client() as client:
                r_res = await client.get(
                    "/clarification_runs",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.desc",
                        "limit": "1",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(r_res)
                runs = r_res.json()
                if not runs:
                    return None
                run_row = runs[0]
                run_id = run_row["id"]

                q_res = await client.get(
                    "/clarification_questions",
                    params={
                        "clarification_run_id": f"eq.{run_id}",
                        "project_id": f"eq.{project_id}",
                        "order": "id.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(q_res)

                d_res = await client.get(
                    "/decision_records",
                    params={
                        "clarification_run_id": f"eq.{run_id}",
                        "project_id": f"eq.{project_id}",
                        "order": "id.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(d_res)

                resp_res = await client.get(
                    "/clarification_responses",
                    params={
                        "clarification_run_id": f"eq.{run_id}",
                        "project_id": f"eq.{project_id}",
                        "order": "responded_at.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(resp_res)

                return ClarificationRunResult(
                    clarification_run_id=run_id,
                    project_id=run_row["project_id"],
                    project_category=run_row["project_category"],
                    analysis_run_id=run_row["analysis_run_id"],
                    extraction_run_id=run_row["extraction_run_id"],
                    generation_status=run_row["generation_status"],
                    source_fingerprint=run_row["source_fingerprint"],
                    source_revisions=dict(run_row.get("source_revisions") or {}),
                    is_stale=bool(run_row.get("is_stale", False)),
                    provider=run_row["provider"],
                    model=run_row["model"],
                    prompt_version=run_row["prompt_version"],
                    fallback_used=bool(run_row.get("fallback_used", False)),
                    retry_count=int(run_row.get("retry_count", 0)),
                    max_questions_limit=int(run_row.get("max_questions_limit", 10)),
                    total_unresolved_issues=int(run_row.get("total_unresolved_issues", 0)),
                    deferred_issue_ids=list(run_row.get("deferred_issue_ids") or []),
                    remaining_unresolved_issue_ids=list(
                        run_row.get("remaining_unresolved_issue_ids") or []
                    ),
                    questions=[self._row_to_question(row) for row in q_res.json()],
                    decisions=[self._row_to_decision(row) for row in d_res.json()],
                    responses=[self._row_to_response(row) for row in resp_res.json()],
                    warnings=list(run_row.get("warnings") or []),
                    rejected_questions=list(run_row.get("rejected_questions") or []),
                    storage_mode="supabase",
                    storage_notice=(
                        "Persisted in Supabase PostgreSQL with project-owner Row Level Security."
                    ),
                    created_at=run_row["created_at"],
                    updated_at=run_row["updated_at"],
                )
        except httpx.HTTPError as exc:
            logger.warning("Supabase get clarification run network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    @staticmethod
    def _build_question_and_decision_patches(
        question: ClarificationQuestion,
        decision: DecisionRecord,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        q_patch = {
            "question_text": question.question_text,
            "original_question_text": question.original_question_text,
            "status": str(question.status),
            "review_status": str(question.review_status),
            "ready_to_share": question.ready_to_share,
            "selected_decision_option": (
                str(question.selected_decision_option)
                if question.selected_decision_option
                else None
            ),
            "answer_type": str(question.answer_type),
            "decision_owner": str(question.decision_owner),
            "proposal_text": question.proposal_text,
            "approval_state": str(question.approval_state),
            "client_confirmation": str(question.client_confirmation),
            "latest_response_summary": question.latest_response_summary,
            "response_count": question.response_count,
            "answer_completeness": question.answer_completeness,
            "follow_up_suggestions": question.follow_up_suggestions,
            "linked_reconciliation_id": question.linked_reconciliation_id,
            "updated_at": (question.updated_at.isoformat() if question.updated_at else None),
        }
        d_patch = {
            "decision_owner": str(decision.decision_owner),
            "decision_status": decision.decision_status,
            "selected_option": str(decision.selected_option) if decision.selected_option else None,
            "proposed_solution": decision.proposed_solution,
            "recorded_response": decision.recorded_response,
            "recorded_by": decision.recorded_by,
            "response_source_type": (
                str(decision.response_source_type) if decision.response_source_type else None
            ),
            "origin_of_decision": str(decision.origin_of_decision),
            "review_status": str(decision.review_status),
            "client_confirmation": str(decision.client_confirmation),
            "approval_state": str(decision.approval_state),
            "updated_at": (decision.updated_at.isoformat() if decision.updated_at else None),
        }
        return q_patch, d_patch

    async def update_question_and_decision(
        self,
        *,
        owner_id: str,
        project_id: str,
        clarification_run_id: str,
        question: ClarificationQuestion,
        decision: DecisionRecord,
        expected_updated_at: datetime | None = None,
    ) -> None:
        q_patch, d_patch = self._build_question_and_decision_patches(question, decision)
        try:
            async with self._client() as client:
                rpc_res = await client.post(
                    "/rpc/update_question_and_decision_atomic",
                    json={
                        "p_project_id": project_id,
                        "p_clarification_run_id": clarification_run_id,
                        "p_question_id": question.question_id,
                        "p_question_patch": q_patch,
                        "p_decision_id": decision.decision_id,
                        "p_decision_patch": d_patch,
                        "p_expected_updated_at": (
                            expected_updated_at.isoformat() if expected_updated_at else None
                        ),
                    },
                )
                self._raise_for_postgrest_error(rpc_res)
        except httpx.HTTPError as exc:
            logger.warning("Supabase update question network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def append_response_and_update(
        self,
        *,
        owner_id: str,
        project_id: str,
        clarification_run_id: str,
        response: ClarificationResponse,
        question: ClarificationQuestion,
        decision: DecisionRecord,
        expected_updated_at: datetime | None = None,
    ) -> None:
        resp_row = {
            "id": response.response_id,
            "clarification_run_id": clarification_run_id,
            "project_id": project_id,
            "question_id": response.question_id,
            "related_requirement_id": response.related_requirement_id,
            "answer_type": str(response.answer_type),
            "decision_option": (
                str(response.decision_option) if response.decision_option else None
            ),
            "decision_owner": str(response.decision_owner),
            "response_text": response.response_text,
            "explanatory_note": response.explanatory_note,
            "proposal_text": response.proposal_text,
            "selected_option": response.selected_option,
            "responded_by": response.responded_by,
            "response_source_type": str(response.response_source_type),
            "provided_by_client_directly": response.provided_by_client_directly,
            "client_confirmation": str(response.client_confirmation),
            "approval_state": str(response.approval_state),
            "creates_conflict": response.creates_conflict,
            "conflict_summary": response.conflict_summary,
            "responded_at": response.responded_at.isoformat(),
        }
        q_patch, d_patch = self._build_question_and_decision_patches(question, decision)
        try:
            async with self._client() as client:
                rpc_res = await client.post(
                    "/rpc/append_clarification_response_atomic",
                    json={
                        "p_project_id": project_id,
                        "p_clarification_run_id": clarification_run_id,
                        "p_response": resp_row,
                        "p_question_id": question.question_id,
                        "p_question_patch": q_patch,
                        "p_decision_id": decision.decision_id,
                        "p_decision_patch": d_patch,
                        "p_expected_updated_at": (
                            expected_updated_at.isoformat() if expected_updated_at else None
                        ),
                    },
                )
                self._raise_for_postgrest_error(rpc_res)
        except httpx.HTTPError as exc:
            logger.warning("Supabase append response network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc


@lru_cache
def get_in_memory_clarification_store() -> InMemoryClarificationStore:
    return InMemoryClarificationStore()


@lru_cache
def get_clarification_flight_coordinator() -> ClarificationFlightCoordinator:
    return ClarificationFlightCoordinator()


def get_clarification_store(
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ClarificationStore:
    """Return memory or RLS-enforced Supabase clarification store for the caller."""
    if settings.storage_backend == "memory":
        return get_in_memory_clarification_store()

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise RuntimeError("Supabase persistence configuration is incomplete.")

    return SupabaseClarificationStore(
        supabase_url=settings.supabase_url,
        publishable_key=settings.supabase_publishable_key,
        access_token=current_user.access_token,
        timeout_seconds=settings.supabase_timeout_seconds,
    )
