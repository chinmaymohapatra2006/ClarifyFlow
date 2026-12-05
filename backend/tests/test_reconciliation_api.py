"""Authenticated API, Section 43 Tests A-E, safety, fallback, and Supabase tests."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.db.clarification_store import (
    ClarificationFlightCoordinator,
    InMemoryClarificationStore,
    get_clarification_flight_coordinator,
    get_clarification_store,
)
from app.db.dependencies import get_project_repository
from app.db.memory import InMemoryProjectRepository
from app.db.reconciliation_store import (
    InMemoryReconciliationStore,
    ReconciliationFlightCoordinator,
    SupabaseReconciliationStore,
    get_in_memory_reconciliation_store,
    get_reconciliation_flight_coordinator,
    get_reconciliation_store,
)
from app.main import create_app
from app.providers import (
    AIProviderKind,
    AIProviderManager,
    GeminiProvider,
    GroqProvider,
    MockProvider,
)
from app.providers.dependencies import get_ai_provider_manager
from app.schemas.enums import ApprovalState
from app.schemas.reconciliation import (
    ReconciliationProposal,
    ReconciliationRunResult,
    ResponseInterpretation,
)
from app.services.ambiguity_service import (
    InMemoryAmbiguityRunStore,
    get_ambiguity_run_store,
)
from app.services.extraction_service import (
    InMemoryExtractionRunStore,
    get_extraction_run_store,
)


def _mock_manager_for(
    *,
    extraction_payload: dict | None = None,
    ambiguity_payload: dict | None = None,
    clarification_payload: dict | None = None,
    reconcile_payload: dict | None = None,
    scenario: str = "success",
) -> AIProviderManager:
    fixtures: dict[str, dict] = {}
    if extraction_payload is not None:
        fixtures["requirement_extraction"] = extraction_payload
    if ambiguity_payload is not None:
        fixtures["ambiguity_detection"] = ambiguity_payload
    if clarification_payload is not None:
        fixtures["clarification_generation"] = clarification_payload
    if reconcile_payload is not None:
        fixtures["clarification_reconciliation"] = reconcile_payload
    mock = MockProvider(scenario=scenario, fixtures=fixtures)  # type: ignore[arg-type]
    return AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
        base_backoff_seconds=0.0,
    )


def _empty_llm_reconcile() -> dict:
    return {
        "completeness": "complete",
        "addresses_question": True,
        "interpreted_facts": [],
        "remaining_uncertainties": [],
        "detected_conflicts": [],
        "follow_up_questions": [],
        "cross_question_matches": [],
        "proposed_changes": [],
        "suggested_decision_owner": "client_decides",
        "warnings": [],
    }


def _seed_section43_project(client: TestClient) -> tuple[str, list[str], list[dict]]:
    res = client.post(
        "/api/projects",
        json={
            "title": "Clothing E-commerce Website",
            "description": "Clothing store reconciliation test",
            "category": "website_development",
            "sources": [
                {
                    "source_type": "written_message",
                    "content": (
                        "I want an online clothing store with product listings, product "
                        "search, and online payments. It must work on mobile devices. I will "
                        "provide the product photographs. We do not need a loyalty program."
                    ),
                    "entered_by": "client",
                    "client_confirmation": "client_stated",
                    "evidence_origin": "client_direct",
                },
                {
                    "source_type": "phone_call_notes",
                    "title": "Call Notes",
                    "content": (
                        "The client mentioned five main pages. They have not selected a "
                        "payment gateway. They want the website completed ASAP. Discount "
                        "coupons might be added later."
                    ),
                    "entered_by": "freelancer",
                },
                {
                    "source_type": "email",
                    "title": "Follow-up Email",
                    "content": (
                        "We now expect six main pages instead of five. "
                        "Include a contact form in the initial scope."
                    ),
                    "entered_by": "client",
                    "client_confirmation": "client_stated",
                    "evidence_origin": "client_direct",
                },
            ],
        },
    )
    assert res.status_code == 201
    proj = res.json()
    pid = proj["project_id"]
    sids = [s["source_id"] for s in proj["sources"]]

    mgr = _mock_manager_for(
        extraction_payload={
            "candidates": [
                {
                    "title": "Online payments",
                    "description": "Online payments are required.",
                    "extraction_category": "functional",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sids[0], "quoted_text": "online payments"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "No loyalty program",
                    "description": "Loyalty program excluded.",
                    "extraction_category": "exclusion",
                    "scope_type": "explicit_exclusion",
                    "stated_actor": "client",
                    "evidence": [
                        {"source_id": sids[0], "quoted_text": "We do not need a loyalty program"}
                    ],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Five main pages",
                    "description": "Website should have five main pages.",
                    "extraction_category": "deliverable",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sids[1], "quoted_text": "five main pages"}],
                    "is_potential_conflict": True,
                    "conflict_note": "Five vs six pages",
                },
                {
                    "title": "ASAP completion timeline",
                    "description": "Complete ASAP.",
                    "extraction_category": "timeline",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sids[1], "quoted_text": "completed ASAP"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Discount coupons might be added later",
                    "description": "Tentative discount coupons.",
                    "extraction_category": "tentative",
                    "scope_type": "tentative_idea",
                    "stated_actor": "unspecified",
                    "evidence": [
                        {
                            "source_id": sids[1],
                            "quoted_text": "Discount coupons might be added later",
                        }
                    ],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Six main pages",
                    "description": "Follow-up expects six main pages.",
                    "extraction_category": "deliverable",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [
                        {"source_id": sids[2], "quoted_text": "six main pages instead of five"}
                    ],
                    "is_potential_conflict": True,
                    "conflict_note": "Five vs six pages",
                },
            ],
            "warnings": [],
        },
        ambiguity_payload={
            "assessments": [],
            "missing_decisions": [],
            "conflicts": [],
            "warnings": [],
        },
        clarification_payload={"questions": [], "warnings": []},
        reconcile_payload=_empty_llm_reconcile(),
    )
    client.app.dependency_overrides[get_ai_provider_manager] = lambda: mgr  # type: ignore[union-attr]
    assert client.post(f"/api/projects/{pid}/extract").status_code == 200
    assert client.post(f"/api/projects/{pid}/analyze-ambiguity").status_code == 200
    gen_res = client.post(f"/api/projects/{pid}/clarifications/generate")
    assert gen_res.status_code == 200
    return pid, sids, gen_res.json()["questions"]


def test_section43_response_tests_a_through_e_and_safe_draft_application(
    client: TestClient,
) -> None:
    pid, sids, questions = _seed_section43_project(client)

    q_pages = next(q for q in questions if "page" in q["question_text"].lower())
    q_time = next(q for q in questions if "completion date" in q["question_text"].lower())
    q_pay = next(q for q in questions if "payment gateway" in q["question_text"].lower())
    q_coupon = next(q for q in questions if "coupon" in q["question_text"].lower())

    # Guard: cannot reconcile without a recorded response -> 422
    no_resp = client.post(f"/api/projects/{pid}/clarifications/{q_time['question_id']}/reconcile")
    assert no_resp.status_code == 422
    assert no_resp.json()["error"]["code"] == "RESPONSE_REQUIRED"

    # Response Test A: Complete deadline answer -> December 20, 2026
    assert (
        client.post(
            f"/api/projects/{pid}/clarifications/{q_time['question_id']}/responses",
            json={"decision_option": "client_specifies", "response_text": "December 20, 2026."},
        ).status_code
        == 201
    )
    rec_a = client.post(f"/api/projects/{pid}/clarifications/{q_time['question_id']}/reconcile")
    assert rec_a.status_code == 200
    body_a = rec_a.json()
    assert body_a["interpretation"]["completeness"] == "complete"
    assert len(body_a["proposals"]) == 1
    assert body_a["proposals"][0]["approval_state"] == "not_approved"

    # Response Test B: Partial page-count answer -> Six pages
    assert (
        client.post(
            f"/api/projects/{pid}/clarifications/{q_pages['question_id']}/responses",
            json={"decision_option": "client_specifies", "response_text": "Six pages."},
        ).status_code
        == 201
    )
    rec_b = client.post(f"/api/projects/{pid}/clarifications/{q_pages['question_id']}/reconcile")
    assert rec_b.status_code == 200
    body_b = rec_b.json()
    assert body_b["interpretation"]["completeness"] == "partial"
    assert len(body_b["interpretation"]["follow_up_questions"]) >= 1
    assert body_b["proposals"][0]["change_type"] == "scope_revision"
    prop_pages = body_b["proposals"][0]

    # Response Test C: Developer recommendation -> developer_proposes, NO auto provider chosen
    assert (
        client.post(
            f"/api/projects/{pid}/clarifications/{q_pay['question_id']}/responses",
            json={
                "decision_option": "developer_proposes",
                "response_text": "The developer can recommend one.",
            },
        ).status_code
        == 201
    )
    rec_c = client.post(f"/api/projects/{pid}/clarifications/{q_pay['question_id']}/reconcile")
    assert rec_c.status_code == 200
    assert rec_c.json()["interpretation"]["decision_ownership_effect"] == "developer_proposes"

    # Response Test D: Deferred coupons
    assert (
        client.post(
            f"/api/projects/{pid}/clarifications/{q_coupon['question_id']}/responses",
            json={"decision_option": "decide_later", "response_text": "We will decide later."},
        ).status_code
        == 201
    )
    rec_d = client.post(f"/api/projects/{pid}/clarifications/{q_coupon['question_id']}/reconcile")
    assert rec_d.status_code == 200
    assert rec_d.json()["interpretation"]["completeness"] == "deferred"

    # Response Test E: Scope conflict ("The client said payments are not necessary anymore.")
    assert (
        client.post(
            f"/api/projects/{pid}/clarifications/{q_pay['question_id']}/responses",
            json={
                "response_text": "The client said payments are not necessary anymore.",
                "response_source_type": "phone_call_notes",
                "provided_by_client_directly": False,
            },
        ).status_code
        == 201
    )
    rec_e = client.post(
        f"/api/projects/{pid}/clarifications/{q_pay['question_id']}/reconcile",
        json={"force_reconcile": True},
    )
    assert rec_e.status_code == 200
    body_e = rec_e.json()
    assert body_e["interpretation"]["completeness"] == "conflicting"
    assert len(body_e["interpretation"]["detected_conflicts"]) >= 1
    assert any(p["change_type"] == "propose_scope_exclusion" for p in body_e["proposals"])

    # Security: arbitrary approved=true payload on review endpoint -> 422
    bad_rev = client.post(
        f"/api/projects/{pid}/reconciliation-proposals/{prop_pages['proposal_id']}/review",
        json={"action": "accept_for_draft", "expected_revision": 1, "approved": True},
    )
    assert bad_rev.status_code == 422

    # Wrong revision -> 409 REVISION_CONFLICT
    bad_ver = client.post(
        f"/api/projects/{pid}/reconciliation-proposals/{prop_pages['proposal_id']}/review",
        json={"action": "accept_for_draft", "expected_revision": 99},
    )
    assert bad_ver.status_code == 409
    assert bad_ver.json()["error"]["code"] == "REVISION_CONFLICT"

    # Human accept for working draft -> updates ONLY page req, preserves original & payments
    before_list = client.get(f"/api/projects/{pid}/reconciliation-proposals").json()
    before_reqs = {
        d["requirement_id"]: d for d in before_list["working_draft_requirements"]
    }
    pay_req_id = next(
        rid for rid, d in before_reqs.items() if "payment" in d["title"].lower()
    )

    acc_res = client.post(
        f"/api/projects/{pid}/reconciliation-proposals/{prop_pages['proposal_id']}/review",
        json={
            "action": "accept_for_draft",
            "expected_revision": 1,
            "review_note": "Accepted six pages into draft",
        },
    )
    assert acc_res.status_code == 200
    acc_data = acc_res.json()
    assert acc_data["proposal"]["review_status"] == "accepted_for_draft"
    assert acc_data["proposal"]["applied_to_draft"] is True
    assert acc_data["proposal"]["approval_state"] == "not_approved"
    assert acc_data["updated_requirement"]["revision"] == 2
    assert acc_data["updated_requirement"]["approval_state"] == "not_approved"
    assert acc_data["revision_entry"]["previous_description"] == before_reqs[
        acc_data["updated_requirement"]["requirement_id"]
    ]["draft_description"]

    # Unrelated requirement (payments) stays completely untouched; original sources preserved
    after_list = client.get(f"/api/projects/{pid}/reconciliation-proposals").json()
    after_reqs = {
        d["requirement_id"]: d for d in after_list["working_draft_requirements"]
    }
    assert after_reqs[pay_req_id]["draft_description"] == before_reqs[pay_req_id][
        "draft_description"
    ]
    assert after_reqs[pay_req_id]["revision"] == 1
    assert len(client.get(f"/api/projects/{pid}/sources").json()) == 3

    # Reject a timeline proposal leaving requirements unchanged
    prop_time = body_a["proposals"][0]
    rej_res = client.post(
        f"/api/projects/{pid}/reconciliation-proposals/{prop_time['proposal_id']}/review",
        json={"action": "reject", "expected_revision": 1, "review_note": "Rejected"},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["proposal"]["review_status"] == "rejected"
    assert rej_res.json()["updated_requirement"] is None

    # Edit source -> stale proposals cannot be applied (409 STALE_PROPOSAL)
    assert (
        client.patch(
            f"/api/projects/{pid}/sources/{sids[0]}",
            json={"content": "Updated clothing website description with extra scope."},
        ).status_code
        == 200
    )
    prop_excl = next(
        p for p in body_e["proposals"] if p["change_type"] == "propose_scope_exclusion"
    )
    stale_apply = client.post(
        f"/api/projects/{pid}/reconciliation-proposals/{prop_excl['proposal_id']}/review",
        json={"action": "accept_for_draft", "expected_revision": 1},
    )
    assert stale_apply.status_code == 409
    assert stale_apply.json()["error"]["code"] == "STALE_PROPOSAL"


def test_cross_user_isolation_and_gemini_to_groq_reconciliation_fallback() -> None:
    settings = Settings(environment="test")
    repo = InMemoryProjectRepository()
    ext_store = InMemoryExtractionRunStore()
    amb_store = InMemoryAmbiguityRunStore()
    clr_store = InMemoryClarificationStore()
    rec_store = InMemoryReconciliationStore()
    active_user = AuthenticatedUser(user_id="alice", email="alice@example.com")

    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_project_repository] = lambda: repo
    app.dependency_overrides[get_extraction_run_store] = lambda: ext_store
    app.dependency_overrides[get_ambiguity_run_store] = lambda: amb_store
    app.dependency_overrides[get_clarification_store] = lambda: clr_store
    app.dependency_overrides[get_clarification_flight_coordinator] = (
        ClarificationFlightCoordinator
    )
    app.dependency_overrides[get_reconciliation_store] = lambda: rec_store
    app.dependency_overrides[get_in_memory_reconciliation_store] = lambda: rec_store
    app.dependency_overrides[get_reconciliation_flight_coordinator] = (
        ReconciliationFlightCoordinator
    )
    app.dependency_overrides[get_current_user] = lambda: active_user
    client = TestClient(app, raise_server_exceptions=False)

    created = client.post(
        "/api/projects",
        json={
            "title": "Private Recon Project",
            "category": "website_development",
            "sources": [{"source_type": "written_message", "content": "Modern fast site ASAP."}],
        },
    ).json()
    pid = created["project_id"]
    sid = created["sources"][0]["source_id"]

    mgr = _mock_manager_for(
        extraction_payload={
            "candidates": [
                {
                    "title": "ASAP site",
                    "description": "Complete ASAP.",
                    "extraction_category": "timeline",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sid, "quoted_text": "ASAP"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                }
            ],
            "warnings": [],
        },
        ambiguity_payload={
            "assessments": [],
            "missing_decisions": [],
            "conflicts": [],
            "warnings": [],
        },
        clarification_payload={"questions": [], "warnings": []},
        reconcile_payload=_empty_llm_reconcile(),
    )
    app.dependency_overrides[get_ai_provider_manager] = lambda: mgr
    assert client.post(f"/api/projects/{pid}/extract").status_code == 200
    assert client.post(f"/api/projects/{pid}/analyze-ambiguity").status_code == 200
    q = client.post(f"/api/projects/{pid}/clarifications/generate").json()["questions"][0]
    qid = q["question_id"]
    assert (
        client.post(
            f"/api/projects/{pid}/clarifications/{qid}/responses",
            json={"decision_option": "client_specifies", "response_text": "December 22, 2026."},
        ).status_code
        == 201
    )

    # Configure Gemini timeout -> Groq success via httpx.MockTransport
    def failing_gemini(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=req)

    def working_groq(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(_empty_llm_reconcile())}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 40, "total_tokens": 90},
            },
        )

    fb_mgr = AIProviderManager(
        providers={
            AIProviderKind.GEMINI: GeminiProvider(
                api_key="g-key", transport=httpx.MockTransport(failing_gemini)
            ),
            AIProviderKind.GROQ: GroqProvider(
                api_key="q-key", transport=httpx.MockTransport(working_groq)
            ),
        },
        primary_provider=AIProviderKind.GEMINI,
        fallback_provider=AIProviderKind.GROQ,
        enable_fallback=True,
        max_retries=0,
        base_backoff_seconds=0.0,
    )
    app.dependency_overrides[get_ai_provider_manager] = lambda: fb_mgr

    rec = client.post(f"/api/projects/{pid}/clarifications/{qid}/reconcile")
    assert rec.status_code == 200
    assert rec.json()["provider"] == "groq"
    assert rec.json()["fallback_used"] is True
    prop_id = rec.json()["proposals"][0]["proposal_id"]

    # Switch to Bob -> 404 across all reconciliation routes
    active_user = AuthenticatedUser(user_id="bob", email="bob@example.com")
    assert (
        client.post(f"/api/projects/{pid}/clarifications/{qid}/reconcile").status_code == 404
    )
    assert client.get(f"/api/projects/{pid}/reconciliation-proposals").status_code == 404
    assert (
        client.get(f"/api/projects/{pid}/reconciliation-proposals/{prop_id}").status_code == 404
    )
    assert (
        client.post(
            f"/api/projects/{pid}/reconciliation-proposals/{prop_id}/review",
            json={"action": "reject", "expected_revision": 1},
        ).status_code
        == 404
    )


def test_reconciliation_sql_migration_and_supabase_store_rls() -> None:
    sql_path = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "0003_engine3_reconciliation.sql"
    )
    sql = sql_path.read_text(encoding="utf-8").lower()
    for tbl in (
        "public.reconciliation_runs",
        "public.reconciliation_proposals",
        "public.working_draft_requirements",
        "public.draft_requirement_revisions",
    ):
        assert f"create table if not exists {tbl}" in sql
        assert f"alter table {tbl} enable row level security" in sql
        assert f"alter table {tbl} force row level security" in sql
    assert "owner_id = auth.uid()" in sql
    assert "trg_project_sources_mark_reconciliation_stale" in sql

    calls: list[tuple[str, str]] = []
    now = datetime.now(UTC)

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path))
        assert req.headers["Authorization"] == "Bearer supa-jwt"
        if req.method == "POST":
            return httpx.Response(201)
        if req.method == "GET" and req.url.path.endswith("/reconciliation_proposals"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "PROP-1",
                        "reconciliation_run_id": "rec_1",
                        "project_id": "proj_s",
                        "response_id": "RES-1",
                        "question_id": "QUE-1",
                        "related_requirement_ids": ["REQ-1"],
                        "related_issue_ids": ["ISS-1"],
                        "change_type": "clarify_requirement",
                        "current_value": "ASAP",
                        "proposed_value": "Dec 20",
                        "reason": "Clarified",
                        "evidence_ids": [],
                        "source_fingerprint": "fp",
                        "requirement_revision": 1,
                        "revision": 1,
                        "is_stale": False,
                        "review_status": "pending_review",
                        "applied_to_draft": False,
                        "approval_state": "not_approved",
                        "client_confirmation": "unverified",
                        "created_at": now.isoformat(),
                        "updated_at": now.isoformat(),
                    }
                ],
            )
        return httpx.Response(200, json=[])

    store = SupabaseReconciliationStore(
        supabase_url="https://demo.supabase.co",
        publishable_key="sb_pub",
        access_token="supa-jwt",
        transport=httpx.MockTransport(handler),
    )

    interp = ResponseInterpretation(
        interpretation_id="INT-1",
        project_id="proj_s",
        question_id="QUE-1",
        response_id="RES-1",
        response_ids=["RES-1"],
        analysis_run_id="amb_1",
        completeness="complete",
        addresses_question=True,
        source_fingerprint="fp",
        created_at=now,
    )
    prop = ReconciliationProposal(
        proposal_id="PROP-1",
        reconciliation_run_id="rec_1",
        project_id="proj_s",
        response_id="RES-1",
        question_id="QUE-1",
        related_requirement_ids=["REQ-1"],
        change_type="clarify_requirement",
        current_value="ASAP",
        proposed_value="Dec 20",
        reason="Clarified",
        source_fingerprint="fp",
        approval_state=ApprovalState.NOT_APPROVED,
        created_at=now,
        updated_at=now,
    )
    rec_run = ReconciliationRunResult(
        reconciliation_run_id="rec_1",
        project_id="proj_s",
        question_id="QUE-1",
        response_ids=["RES-1"],
        clarification_run_id="clr_1",
        analysis_run_id="amb_1",
        source_fingerprint="fp",
        provider=AIProviderKind.MOCK,
        model="mock",
        prompt_version="reconcile-v1",
        interpretation=interp,
        proposals=[prop],
        created_at=now,
    )

    async def run_supa() -> None:
        await store.save_reconciliation_run("alice", rec_run)
        props = await store.list_proposals("alice", "proj_s")
        assert len(props) == 1
        assert props[0].proposal_id == "PROP-1"

    asyncio.run(run_supa())
    assert ("POST", "/rest/v1/reconciliation_runs") in calls
    assert ("GET", "/rest/v1/reconciliation_proposals") in calls
