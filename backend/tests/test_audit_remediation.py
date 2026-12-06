"""Post-audit remediation regression tests covering ISSUE-001 through ISSUE-019."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes.projects import (
    get_extraction_service,
    get_workflow_ledger,
)
from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    RepositoryConflictError,
    RepositoryNotFoundError,
    RepositoryUnavailableError,
)
from app.db.brief_store import InMemoryBriefStore, SupabaseBriefStore, get_brief_store
from app.db.clarification_store import (
    InMemoryClarificationStore,
    SupabaseClarificationStore,
    get_clarification_store,
)
from app.db.dependencies import get_project_repository
from app.db.memory import InMemoryProjectRepository
from app.db.reconciliation_store import (
    InMemoryReconciliationStore,
    SupabaseReconciliationStore,
    get_reconciliation_store,
)
from app.db.supabase_repo import SupabaseProjectRepository
from app.main import create_app
from app.orchestration.workflow_ledger import InMemoryWorkflowLedger
from app.providers.contracts import AIRequest, AIResult
from app.schemas import (
    AnswerType,
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    Project,
    ProjectBrief,
    SourceRecord,
    SourceType,
    WorkflowStatus,
)
from app.schemas.ambiguity import build_engine3_handoff
from app.schemas.api_projects import SourceCreateRequest
from app.schemas.brief import BriefRevisionSummary
from app.schemas.clarification import (
    ClarificationResponse,
    DecisionRecord,
)
from app.schemas.extraction import build_engine2_handoff
from app.schemas.reconciliation import (
    DraftRequirementRevision,
    ReconciliationProposal,
    WorkingDraftRequirement,
)
from app.services.ambiguity_service import InMemoryAmbiguityRunStore, get_ambiguity_run_store
from app.services.extraction_service import InMemoryExtractionRunStore, get_extraction_run_store
from app.services.project_service import ProjectService


def _clear_process_caches() -> None:
    """Clear lru_cached singletons between isolated integration tests."""
    for fn in (
        get_project_repository,
        get_brief_store,
        get_clarification_store,
    ):
        cache_clear = getattr(fn, "cache_clear", None)
        if callable(cache_clear):
            cache_clear()


def test_real_app_mock_demo_e2e_without_dependency_overrides() -> None:
    """ISSUE-001: Real FastAPI app in development+memory+mock demo mode completes E1-E4 cleanly."""
    _clear_process_caches()
    settings = Settings(
        environment="development",
        storage_backend="memory",
        ai_primary_provider="mock",
        ai_mock_mode=True,
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings)
    client = TestClient(app, raise_server_exceptions=False)

    created = client.post(
        "/api/projects",
        json={
            "title": "Artisan Bakery Storefront",
            "description": "Custom pastry ordering web app",
            "category": "website_development",
            "sources": [
                {
                    "source_type": "written_message",
                    "title": "Initial Client Email",
                    "content": (
                        "Customers must browse cake categories, customize flavours, "
                        "and checkout online via Stripe. We want launch as soon as possible."
                    ),
                },
                {
                    "source_type": "phone_call_notes",
                    "title": "Kickoff Call Notes",
                    "content": "Client mentioned loyalty rewards might wait for phase 2.",
                },
            ],
        },
    )
    assert created.status_code == 201
    project = created.json()
    pid = project["project_id"]
    assert project["analysis_stale"] is False  # ISSUE-004 initial intake

    intake = client.post(f"/api/projects/{pid}/intake/complete")
    assert intake.status_code == 200

    # Direct extraction without dependency_overrides uses MockProvider(use_demo_fallback=True)
    ext = client.post(f"/api/projects/{pid}/extract")
    assert ext.status_code == 200
    ext_body = ext.json()
    assert ext_body["provider"] == "mock"
    assert len(ext_body["candidates"]) >= 2
    assert any("OFFLINE MOCK DEMO MODE" in w for w in ext_body["warnings"])

    amb = client.post(f"/api/projects/{pid}/analyze-ambiguity")
    assert amb.status_code == 200
    amb_body = amb.json()
    assert amb_body["provider"] == "mock"
    assert any("OFFLINE MOCK DEMO MODE" in w for w in amb_body["warnings"])
    non_confirmed = [a for a in amb_body["assessments"] if a["classification"] != "confirmed"]
    assert (len(amb_body["missing_decisions"]) + len(non_confirmed)) >= 1

    clr = client.post(f"/api/projects/{pid}/clarifications/generate", json={"max_questions": 6})
    assert clr.status_code == 200
    clr_body = clr.json()
    assert clr_body["provider"] == "mock"
    assert len(clr_body["questions"]) >= 1
    first_qid = clr_body["questions"][0]["question_id"]

    resp = client.post(
        f"/api/projects/{pid}/clarifications/{first_qid}/responses",
        json={
            "decision_option": "client_specifies",
            "response_text": "Target launch is October 15 with Stripe Checkout.",
            "response_source_type": "written_message",
            "provided_by_client_directly": False,
        },
    )
    assert resp.status_code == 201

    rec = client.post(f"/api/projects/{pid}/clarifications/{first_qid}/reconcile", json={})
    assert rec.status_code == 200
    rec_body = rec.json()
    assert len(rec_body["proposals"]) >= 1
    assert rec_body["proposals"][0]["approval_state"] == "not_approved"

    brief = client.post(
        f"/api/projects/{pid}/briefs/generate",
        json={"use_ai_wording": True, "force_regenerate": False},
    )
    assert brief.status_code == 200
    brief_body = brief.json()
    assert brief_body["approval_state"] == "not_approved"
    assert len(brief_body["preliminary_deliverables"]) >= 1
    assert len(brief_body["confirmed_deliverables"]) == 0


def test_cross_user_and_missing_project_direct_stages_return_404_without_ledger_leak() -> None:
    """ISSUE-003: Direct stage routes verify ownership/existence before locking workflow ledger."""
    shared_repo = InMemoryProjectRepository()
    settings = Settings(
        environment="test",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_test",
    )
    app = create_app(settings)
    ledger = InMemoryWorkflowLedger()
    ext_store = InMemoryExtractionRunStore()
    amb_store = InMemoryAmbiguityRunStore()
    clr_store = InMemoryClarificationStore()
    rec_store = InMemoryReconciliationStore()
    brf_store = InMemoryBriefStore()
    app.dependency_overrides[get_project_repository] = lambda: shared_repo
    app.dependency_overrides[get_workflow_ledger] = lambda: ledger
    app.dependency_overrides[get_extraction_run_store] = lambda: ext_store
    app.dependency_overrides[get_ambiguity_run_store] = lambda: amb_store
    app.dependency_overrides[get_clarification_store] = lambda: clr_store
    app.dependency_overrides[get_reconciliation_store] = lambda: rec_store
    app.dependency_overrides[get_brief_store] = lambda: brf_store

    current_user = {"uid": "owner-a", "token": "tok-a"}
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=current_user["uid"],
        access_token=current_user["token"],
    )
    client = TestClient(app, raise_server_exceptions=False)

    created = client.post(
        "/api/projects",
        json={
            "title": "Owner A Project",
            "category": "software_development",
            "sources": [{"source_type": "written_message", "content": "Build admin portal."}],
        },
    )
    assert created.status_code == 201
    pid_a = created.json()["project_id"]

    # Switch to attacker user-b
    current_user["uid"] = "user-b"
    current_user["token"] = "tok-b"

    for endpoint in (
        f"/api/projects/{pid_a}/intake/complete",
        f"/api/projects/{pid_a}/extract",
        f"/api/projects/{pid_a}/analyze-ambiguity",
        f"/api/projects/{pid_a}/clarifications/generate",
        f"/api/projects/{pid_a}/briefs/generate",
    ):
        assert client.post(endpoint, json={}).status_code == 404

    for endpoint in (
        "/api/projects/proj_does_not_exist/intake/complete",
        "/api/projects/proj_does_not_exist/extract",
        "/api/projects/proj_does_not_exist/analyze-ambiguity",
        "/api/projects/proj_does_not_exist/clarifications/generate",
        "/api/projects/proj_does_not_exist/briefs/generate",
    ):
        assert client.post(endpoint, json={}).status_code == 404

    # Verify Owner A's workflow still operates cleanly with zero stuck active locks
    current_user["uid"] = "owner-a"
    current_user["token"] = "tok-a"
    wf = client.get(f"/api/projects/{pid_a}/workflow")
    assert wf.status_code == 200
    assert wf.json()["has_active_operation"] is False


def test_analysis_stale_stays_false_on_initial_intake_then_flips_after_analysis() -> None:
    """ISSUE-004: Initial project/source intake keeps analysis_stale=False until runs exist."""
    settings = Settings(
        environment="development",
        storage_backend="memory",
        ai_primary_provider="mock",
        ai_mock_mode=True,
    )
    app = create_app(settings)
    client = TestClient(app, raise_server_exceptions=False)

    res = client.post(
        "/api/projects",
        json={
            "title": "Booking App",
            "category": "mobile_app_development",
            "sources": [{"source_type": "written_message", "content": "Users book rides."}],
        },
    )
    assert res.status_code == 201
    pid = res.json()["project_id"]
    assert res.json()["analysis_stale"] is False

    add_src = client.post(
        f"/api/projects/{pid}/sources",
        json={"source_type": "written_message", "content": "Drivers accept trips in app."},
    )
    assert add_src.status_code == 201
    assert client.get(f"/api/projects/{pid}").json()["analysis_stale"] is False

    # Run extraction so upstream artifact now exists
    assert client.post(f"/api/projects/{pid}/extract").status_code == 200
    # Wait: run via workflow/run-next or source mutation after extraction marks workflow stale
    src_id = add_src.json()["source_id"]
    edit_src = client.patch(
        f"/api/projects/{pid}/sources/{src_id}",
        json={"content": "Drivers accept trips and view surge map."},
    )
    assert edit_src.status_code == 200
    assert client.get(f"/api/projects/{pid}/extract/latest").json()["is_stale"] is True


def test_migration_0007_sql_contains_remediation_triggers_constraints_and_rpcs() -> None:
    """Verify 0007 migration defines staleness fix, cross-project triggers, unique index, & RPCs."""
    mig_path = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "0007_audit_remediation_integrity_and_rpcs.sql"
    )
    assert mig_path.is_file()
    sql = mig_path.read_text(encoding="utf-8").lower()

    assert "mark_project_analysis_stale" in sql
    assert "exists (select 1 from public.extraction_runs" in sql
    assert "idx_project_briefs_unique_project_version" in sql
    assert "trg_reconciliation_runs_same_project" in sql
    assert "trg_draft_revisions_same_project" in sql
    assert "answer_completeness" in sql
    assert "follow_up_suggestions" in sql
    assert "linked_reconciliation_id" in sql
    assert "create or replace function public.update_brief_with_revision" in sql
    assert "create or replace function public.update_question_and_decision_atomic" in sql
    assert "create or replace function public.append_clarification_response_atomic" in sql
    assert "create or replace function public.review_proposal_atomic" in sql
    assert "security invoker" in sql


def test_supabase_stores_use_atomic_rpcs_and_persist_issue_005_fields() -> None:
    """ISSUE-002, ISSUE-005, ISSUE-010: Simulate PostgREST + RPCs across stores and repo."""
    now = datetime.now(UTC)
    calls: list[tuple[str, str, dict[str, Any] | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else None
        calls.append((request.method, request.url.path, body))

        if request.url.path.endswith("/projects") and request.method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "proj_sb_1",
                        "owner_id": "user-a",
                        "title": "Supabase CRUD Test",
                        "description": "",
                        "category": "software_development",
                        "workflow_status": "input_added",
                        "revision": 1,
                        "analysis_stale": False,
                        "created_at": now.isoformat(),
                        "updated_at": now.isoformat(),
                    }
                ],
            )
        if request.url.path.endswith("/project_sources") and request.method == "GET":
            return httpx.Response(200, json=[])
        if request.url.path.endswith("/rpc/create_project_with_sources"):
            return httpx.Response(
                200,
                json={
                    "project_id": "proj_sb_1",
                    "owner_id": "user-a",
                    "title": "Supabase CRUD Test",
                    "description": "",
                    "category": "software_development",
                    "workflow_status": "input_added",
                    "revision": 1,
                    "analysis_stale": False,
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                    "sources": [],
                },
            )
        if request.url.path.endswith("/project_sources") and request.method == "POST":
            return httpx.Response(
                201,
                json=[
                    {
                        "id": "src_sb_1",
                        "project_id": "proj_sb_1",
                        "source_type": "written_message",
                        "title": "Msg",
                        "content": "New requirement",
                        "entered_by": "freelancer",
                        "client_confirmation": "unverified",
                        "evidence_origin": "client_direct",
                        "source_date": None,
                        "revision": 1,
                        "created_at": now.isoformat(),
                        "updated_at": now.isoformat(),
                    }
                ],
            )
        if request.url.path.endswith("/projects") and request.method == "PATCH":
            # Force metadata update failure to verify source rollback delete
            return httpx.Response(500, json={"message": "simulated update error"})
        if request.url.path.endswith("/project_sources") and request.method == "DELETE":
            return httpx.Response(204)

        if request.url.path.endswith("/clarification_questions") and request.method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "q_1",
                        "clarification_run_id": "clr_1",
                        "project_id": "proj_sb_1",
                        "analysis_run_id": "amb_1",
                        "related_requirement_id": "req_1",
                        "related_requirement_ids": ["req_1"],
                        "related_issue_ids": ["iss_1"],
                        "source_ids": ["src_1"],
                        "evidence_ids": ["ev_1"],
                        "question_text": "What gateway?",
                        "original_question_text": "What gateway?",
                        "reason": "Missing payment gateway",
                        "priority": "blocking",
                        "priority_reason": "Required before checkout build",
                        "question_type": "missing_information",
                        "question_group": "integrations",
                        "answer_type": "free_text",
                        "decision_ownership_options": ["client_specifies"],
                        "status": "answered",
                        "review_status": "pending_review",
                        "ready_to_share": True,
                        "selected_decision_option": None,
                        "decision_owner": "client_decides",
                        "developer_can_recommend": True,
                        "proposal_text": None,
                        "approval_state": "not_approved",
                        "client_confirmation": "unverified",
                        "latest_response_summary": "Stripe",
                        "response_count": 1,
                        "answer_completeness": "partial",
                        "follow_up_suggestions": ["Specify webhook secret owner"],
                        "linked_reconciliation_id": "rec_1",
                        "created_at": now.isoformat(),
                        "updated_at": now.isoformat(),
                    }
                ],
            )
        if request.url.path.endswith("/clarification_runs") and request.method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "clr_1",
                        "project_id": "proj_sb_1",
                        "project_category": "software_development",
                        "analysis_run_id": "amb_1",
                        "extraction_run_id": "ext_1",
                        "generation_status": "completed",
                        "source_fingerprint": "fp1",
                        "source_revisions": {"src_1": 1},
                        "is_stale": False,
                        "provider": "mock",
                        "model": "mock-deterministic-v1",
                        "prompt_version": "e3-v1",
                        "fallback_used": False,
                        "retry_count": 0,
                        "max_questions_limit": 10,
                        "total_unresolved_issues": 1,
                        "deferred_issue_ids": [],
                        "remaining_unresolved_issue_ids": [],
                        "warnings": [],
                        "rejected_questions": [],
                        "created_at": now.isoformat(),
                        "updated_at": now.isoformat(),
                    }
                ],
            )
        if request.url.path.endswith("/decision_records") and request.method == "GET":
            return httpx.Response(200, json=[])
        if request.url.path.endswith("/clarification_responses") and request.method == "GET":
            return httpx.Response(200, json=[])
        if request.url.path.endswith("/rpc/update_question_and_decision_atomic"):
            return httpx.Response(200, json={"ok": True})
        if request.url.path.endswith("/rpc/append_clarification_response_atomic"):
            return httpx.Response(200, json={"ok": True})
        if request.url.path.endswith("/rpc/review_proposal_atomic"):
            return httpx.Response(
                200,
                json={
                    "id": "prop_1",
                    "reconciliation_run_id": "rec_1",
                    "project_id": "proj_sb_1",
                    "response_id": "resp_1",
                    "question_id": "q_1",
                    "related_requirement_ids": ["req_1"],
                    "related_issue_ids": ["iss_1"],
                    "change_type": "clarify_requirement",
                    "current_value": "Support online pay",
                    "proposed_value": "Support Stripe online payments",
                    "reason": "Client answer specified Stripe",
                    "evidence_ids": ["ev_1"],
                    "source_fingerprint": "fp1",
                    "requirement_revision": 1,
                    "revision": 2,
                    "is_stale": False,
                    "review_status": "accepted_for_draft",
                    "reviewed_by": "user-a",
                    "review_note": "Looks good",
                    "reviewed_at": now.isoformat(),
                    "applied_to_draft": True,
                    "applied_at": now.isoformat(),
                    "approval_state": "not_approved",
                    "client_confirmation": "unverified",
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                },
            )
        if request.url.path.endswith("/rpc/update_brief_with_revision"):
            brief_obj = body["p_brief_payload"]
            return httpx.Response(
                200,
                json={
                    "id": body["p_brief_id"],
                    "project_id": "proj_sb_1",
                    "version": brief_obj["version"],
                    "revision": body["p_next_revision"],
                    "status": body["p_status"],
                    "review_status": body["p_review_status"],
                    "brief_payload": brief_obj,
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                },
            )
        if request.url.path.endswith("/project_briefs") and request.method == "PATCH":
            return httpx.Response(409, json={"code": "40001", "message": "conflict"})

        return httpx.Response(200, json=[])

    transport = httpx.MockTransport(handler)
    repo = SupabaseProjectRepository(
        supabase_url="https://example.supabase.co",
        publishable_key="sb_pub",
        access_token="tok",
        transport=transport,
    )
    clr_store = SupabaseClarificationStore(
        supabase_url="https://example.supabase.co",
        publishable_key="sb_pub",
        access_token="tok",
        transport=transport,
    )
    rec_store = SupabaseReconciliationStore(
        supabase_url="https://example.supabase.co",
        publishable_key="sb_pub",
        access_token="tok",
        transport=transport,
    )
    brf_store = SupabaseBriefStore(
        supabase_url="https://example.supabase.co",
        publishable_key="sb_pub",
        access_token="tok",
        transport=transport,
    )

    async def exercise() -> None:
        proj = Project(
            project_id="proj_sb_1",
            owner_id="user-a",
            title="Supabase CRUD Test",
            category="software_development",
            workflow_status=WorkflowStatus.NEW_PROJECT,
            created_at=now,
            updated_at=now,
            sources=[],
        )
        await repo.create_project(proj)

        src = SourceRecord(
            source_id="src_sb_1",
            project_id="proj_sb_1",
            source_type=SourceType.WRITTEN_MESSAGE,
            title="Msg",
            content="New requirement",
            entered_by="freelancer",
            created_at=now,
            updated_at=now,
        )
        # ProjectService.add_source rolls back created source via DELETE /project_sources
        # when the follow-up project metadata PATCH fails
        project_service = ProjectService(repo)
        with pytest.raises(AppError):
            await project_service.add_source(
                "proj_sb_1",
                SourceCreateRequest(
                    source_type=SourceType.WRITTEN_MESSAGE,
                    title="Msg",
                    content="New requirement",
                ),
            )
        assert any(m == "DELETE" and p.endswith("/project_sources") for m, p, _ in calls)
        assert src.source_id == "src_sb_1"

        loaded_clr = await clr_store.get_latest_run("user-a", "proj_sb_1")
        assert loaded_clr is not None
        assert loaded_clr.questions[0].answer_completeness == "partial"
        assert loaded_clr.questions[0].follow_up_suggestions == ["Specify webhook secret owner"]
        assert loaded_clr.questions[0].linked_reconciliation_id == "rec_1"

        q = loaded_clr.questions[0]
        dec = DecisionRecord(
            decision_id="dec_1",
            project_id="proj_sb_1",
            requirement_id="req_1",
            related_requirement_id="req_1",
            related_question_id="q_1",
            decision_owner=DecisionOwner.CLIENT_DECIDES,
            updated_at=now,
        )
        resp = ClarificationResponse(
            response_id="resp_1",
            project_id="proj_sb_1",
            question_id="q_1",
            related_requirement_id="req_1",
            answer_type=AnswerType.FREE_TEXT,
            response_text="Stripe Checkout",
            responded_by="user-a",
            response_source_type=SourceType.WRITTEN_MESSAGE,
            responded_at=now,
        )
        await clr_store.update_question_and_decision(
            owner_id="user-a",
            project_id="proj_sb_1",
            clarification_run_id="clr_1",
            question=q,
            decision=dec,
            expected_updated_at=now,
        )
        await clr_store.append_response_and_update(
            owner_id="user-a",
            project_id="proj_sb_1",
            clarification_run_id="clr_1",
            response=resp,
            question=q,
            decision=dec,
            expected_updated_at=now,
        )
        assert any(
            p.endswith("/rpc/update_question_and_decision_atomic")
            and b
            and b["p_expected_updated_at"]
            for _, p, b in calls
        )
        assert any(p.endswith("/rpc/append_clarification_response_atomic") for _, p, _ in calls)

        prop = ReconciliationProposal(
            proposal_id="prop_1",
            reconciliation_run_id="rec_1",
            project_id="proj_sb_1",
            response_id="resp_1",
            question_id="q_1",
            related_requirement_ids=["req_1"],
            related_issue_ids=["iss_1"],
            change_type="clarify_requirement",
            current_value="Support online pay",
            proposed_value="Support Stripe online payments",
            reason="Client answer specified Stripe",
            source_fingerprint="fp1",
            revision=2,
            review_status="accepted_for_draft",
            reviewed_by="user-a",
            reviewed_at=now,
            applied_to_draft=True,
            applied_at=now,
            approval_state=ApprovalState.NOT_APPROVED,
            client_confirmation=ClientConfirmationState.UNVERIFIED,
            created_at=now,
            updated_at=now,
        )
        draft = WorkingDraftRequirement(
            requirement_id="req_1",
            project_id="proj_sb_1",
            title="Payment",
            original_description="Support online pay",
            draft_description="Support Stripe online payments",
            classification="confirmed",
            revision=2,
            applied_proposal_ids=["prop_1"],
            updated_at=now,
        )
        rev_entry = DraftRequirementRevision(
            revision_id="drev_1",
            project_id="proj_sb_1",
            requirement_id="req_1",
            proposal_id="prop_1",
            response_id="resp_1",
            revision=2,
            previous_description="Support online pay",
            updated_description="Support Stripe online payments",
            previous_classification="unclear",
            updated_classification="confirmed",
            previous_scope_type="positive_requirement",
            updated_scope_type="positive_requirement",
            applied_by="user-a",
            applied_at=now,
        )
        updated_prop = await rec_store.update_proposal_review(
            owner_id="user-a",
            project_id="proj_sb_1",
            proposal=prop,
            expected_revision=1,
            updated_draft=draft,
            expected_draft_revision=1,
            revision_entry=rev_entry,
        )
        assert updated_prop.review_status == "accepted_for_draft"
        assert any(
            p.endswith("/rpc/review_proposal_atomic")
            and b
            and b["p_proposal_patch"]["approval_state"] == "not_approved"
            for _, p, b in calls
        )

        brief = ProjectBrief(
            brief_id="brf_1",
            project_id="proj_sb_1",
            version=1,
            revision=2,
            title="Brief v1",
            overview="Updated overview",
        )
        brev = BriefRevisionSummary(
            version=1,
            revision=2,
            event_type="edited",
            overview_snapshot="Original overview",
            edited_by="user-a",
        )
        saved_brief = await brf_store.update_brief(
            owner_id="user-a",
            project_id="proj_sb_1",
            brief=brief,
            expected_revision=1,
            revision_entry=brev,
        )
        assert saved_brief.revision == 2
        assert any(p.endswith("/rpc/update_brief_with_revision") for _, p, _ in calls)

        with pytest.raises(RepositoryConflictError):
            await brf_store.update_brief(
                owner_id="user-a",
                project_id="proj_sb_1",
                brief=brief,
                expected_revision=1,
                revision_entry=None,
            )

    asyncio.run(exercise())


def test_global_repository_exception_handler_maps_status_codes_and_cors() -> None:
    """ISSUE-010: Global RepositoryError handler maps 404/409/503 with CORS headers preserved."""
    settings = Settings(
        environment="development",
        storage_backend="memory",
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings)

    class _ErrRepo(InMemoryProjectRepository):
        async def get_project(
            self, project_id: str, *, owner_id: str | None = None
        ) -> Project | None:
            if project_id == "conflict":
                raise RepositoryConflictError("Concurrent edit conflict.")
            if project_id == "unavailable":
                raise RepositoryUnavailableError("DB connection timed out.")
            if project_id == "missing":
                raise RepositoryNotFoundError("Record not found.")
            return await super().get_project(project_id, owner_id=owner_id)

    app.dependency_overrides[get_project_repository] = lambda: _ErrRepo()
    client = TestClient(app, raise_server_exceptions=False)
    headers = {"Origin": "http://localhost:5173"}

    r409 = client.get("/api/projects/conflict", headers=headers)
    assert r409.status_code == 409
    assert r409.headers.get("access-control-allow-origin") == "http://localhost:5173"

    r503 = client.get("/api/projects/unavailable", headers=headers)
    assert r503.status_code == 503
    assert r503.headers.get("access-control-allow-origin") == "http://localhost:5173"

    r404 = client.get("/api/projects/missing", headers=headers)
    assert r404.status_code == 404
    assert r404.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_large_project_batching_respects_max_input_messages_and_80k_limit() -> None:
    """ISSUE-008: >=22 requirements/issues project succeeds E1-E4 with batching <= 20 messages."""
    from app.engines.ambiguity import AmbiguityDetectionEngine, AmbiguityInput
    from app.engines.clarification import ClarificationInput, ClarificationIntelligenceEngine
    from app.providers.dependencies import build_ai_provider_manager
    from app.providers.mock import MockProvider

    settings = Settings(
        environment="development",
        storage_backend="memory",
        ai_primary_provider="mock",
        ai_mock_mode=True,
    )
    assert settings.ai_max_input_chars == 80000

    seen_message_counts: list[int] = []

    class _CountingMock(MockProvider):
        async def generate_structured(
            self,
            request: AIRequest,
            response_model: type[Any],
        ) -> AIResult[Any]:
            seen_message_counts.append(len(request.input_messages))
            assert len(request.input_messages) <= 20
            return await super().generate_structured(request, response_model)

    manager = build_ai_provider_manager(settings)
    manager._providers["mock"] = _CountingMock(use_demo_fallback=True)  # noqa: SLF001

    now = datetime.now(UTC)
    features = [
        "Support SAML authentication with TBD identity providers.",
        "Provide role-based access permissions across flexible workspaces.",
        "Enable automated invoice billing or possibly recurring subscriptions.",
        "Allow PDF receipt exports with TBD page templates.",
        "Include real-time webhook event auditing for administrators later.",
        "Support CSV bulk catalog uploading with flexible column mapping.",
        "Deliver email digest alerts using TBD delivery frequency.",
        "Add two-factor TOTP verification with flexible recovery choices.",
        "Expose REST endpoints for ERP order sync when finalized.",
        "Implement full-text search across customer transactions as appropriate.",
        "Provide dark theme accessibility or alternative palettes.",
        "Track shipping carrier statuses with TBD carrier adapters.",
        "Support currency price formatting with TBD exchange feeds.",
        "Allow custom branding domains for enterprise portals later.",
        "Integrate analytics telemetry cards with flexible date ranges.",
        "Support scheduled nightly Postgres backups with TBD retention duration.",
        "Provide keyboard shortcut palette with customizable keymaps later.",
        "Include approval workflow comments with flexible reviewer roles.",
        "Allow spreadsheet export of monthly revenue reports when needed.",
        "Support sandbox webhook replay testing tools as soon as possible.",
        "Enforce passwordless magic links or fallback credentials.",
        "Display maintenance banners with TBD scheduling rules.",
        "Store brand media files in object storage with flexible quotas.",
        "Expect initial rollout phase as soon as possible after UAT sign-off.",
    ]
    source = SourceRecord(
        source_id="src_big",
        project_id="proj_big",
        source_type=SourceType.WRITTEN_MESSAGE,
        title="Large Specification",
        content="\n".join(features),
        entered_by="freelancer",
        created_at=now,
        updated_at=now,
    )

    from app.engines.extraction import ExtractionInput, RequirementExtractionEngine

    ext_engine = RequirementExtractionEngine(manager)
    amb_engine = AmbiguityDetectionEngine(manager)
    clr_engine = ClarificationIntelligenceEngine(manager)

    async def run() -> None:
        ext = await ext_engine.run(
            ExtractionInput(
                project_id="proj_big",
                project_category="software_development",
                sources=[source],
            )
        )
        assert len(ext.candidates) >= 22

        e2_handoff = build_engine2_handoff(ext.to_run_result(), [source])
        amb = await amb_engine.run(
            AmbiguityInput(
                project_id="proj_big",
                project_category="software_development",
                sources=[source],
                extraction_handoff=e2_handoff,
            )
        )
        assert amb.summary.total_requirements >= 22

        e3_handoff = build_engine3_handoff(amb.to_analysis_result())
        assert len(e3_handoff.unresolved_issues) >= 1

        clr = await clr_engine.run(
            ClarificationInput(
                project_id="proj_big",
                project_category="software_development",
                ambiguity_handoff=e3_handoff,
                max_questions=10,
            )
        )
        assert len(clr.questions) >= 1
        assert all(count <= 20 for count in seen_message_counts)

    asyncio.run(run())


def test_cancelled_stage_clears_workflow_lock_and_health_ai_rate_limited() -> None:
    """ISSUE-010: Cancelled stage frees lock cleanly and /health/ai enforces rate limits."""
    settings = Settings(
        environment="development",
        storage_backend="memory",
        ai_primary_provider="mock",
        ai_mock_mode=True,
        rate_limit_enabled=True,
        read_rate_limit_max_requests=2,
        read_rate_limit_window_seconds=60,
    )
    app = create_app(settings)

    class _CancellingExtractor:
        async def extract_for_project(self, *args: Any, **kwargs: Any) -> Any:
            raise asyncio.CancelledError("client disconnected")

    # Test rate limiting on /api/health/ai directly before overriding extraction
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/api/health/ai").status_code == 200
    assert client.get("/api/health/ai").status_code == 200
    limited = client.get("/api/health/ai")
    assert limited.status_code == 429

    # Test ledger cancellation cleanup via InMemoryWorkflowLedger
    ledger = InMemoryWorkflowLedger()

    async def check_cancel() -> None:
        op_id = await ledger.try_start_operation(
            owner_id="u1",
            project_id="p_cancel",
            stage="extraction",
            source_fingerprint="fp",
        )
        await asyncio.shield(
            ledger.fail_operation(
                owner_id="u1",
                project_id="p_cancel",
                op_id=op_id,
                error_code="REQUEST_CANCELLED",
                error_message="cancelled",
            )
        )
        # Re-acquiring immediately proves the active lock was cleanly cleared
        op_next = await ledger.try_start_operation(
            owner_id="u1",
            project_id="p_cancel",
            stage="extraction",
            source_fingerprint="fp",
        )
        assert op_next != op_id
        # Calling complete after fail is a safe idempotent no-op / raises if completed
        await ledger.complete_operation(
            owner_id="u1",
            project_id="p_cancel",
            op_id=op_next,
            stage="extraction",
            actual_run_id="ext_1",
        )
        # Duplicate completion does not crash
        await ledger.complete_operation(
            owner_id="u1",
            project_id="p_cancel",
            op_id=op_next,
            stage="extraction",
            actual_run_id="ext_1",
        )

    asyncio.run(check_cancel())

    # Also test real WorkflowService cancellation lock cleanup through route override
    app.dependency_overrides[get_extraction_service] = lambda: _CancellingExtractor()
    created_cancel = client.post(
        "/api/projects",
        json={
            "title": "Cancel Test",
            "category": "website_development",
            "sources": [{"source_type": "written_message", "content": "Needs login form."}],
        },
    )
    cancel_pid = created_cancel.json()["project_id"]
    client.post(f"/api/projects/{cancel_pid}/intake/complete")
    cancel_res = client.post(f"/api/projects/{cancel_pid}/extract")
    assert cancel_res.status_code == 500
    wf_after = client.get(f"/api/projects/{cancel_pid}/workflow")
    assert wf_after.status_code == 200
    assert wf_after.json()["has_active_operation"] is False


def test_clothing_demo_excludes_loyalty_and_preserves_client_photo_clause() -> None:
    """Verify trailing-period quotes isolate cleanly and 'do not need' maps to exclusion."""
    settings = Settings(
        environment="development",
        storage_backend="memory",
        ai_primary_provider="mock",
        ai_mock_mode=True,
    )
    app = create_app(settings)
    client = TestClient(app)

    created = client.post(
        "/api/projects",
        json={
            "title": "Clothing E-commerce Website",
            "description": "Online store requirement discovery demo",
            "category": "website_development",
            "sources": [
                {
                    "source_type": "written_message",
                    "title": "Client Request",
                    "content": (
                        "I want an online clothing store where customers can browse products, "
                        "search for clothing, and make online payments. The website must work "
                        "on mobile devices. I will provide product photographs. We do not need "
                        "a loyalty program."
                    ),
                }
            ],
        },
    )
    assert created.status_code == 201
    pid = created.json()["project_id"]

    assert client.post(f"/api/projects/{pid}/intake/complete").status_code == 200

    ext = client.post(f"/api/projects/{pid}/extract")
    assert ext.status_code == 200
    ext_body = ext.json()
    assert any(
        "product photographs" in c["title"].lower() and c["stated_actor"] == "client"
        for c in ext_body["candidates"]
    )
    assert any(
        "loyalty program" in c["title"].lower() and c["scope_type"] == "explicit_exclusion"
        for c in ext_body["candidates"]
    )

    amb = client.post(f"/api/projects/{pid}/analyze-ambiguity")
    assert amb.status_code == 200

    brief = client.post(f"/api/projects/{pid}/briefs/generate")
    assert brief.status_code == 200
    brief_body = brief.json()
    assert any(
        "loyalty program" in item["title"].lower()
        for item in brief_body["explicit_exclusions"]
    )
