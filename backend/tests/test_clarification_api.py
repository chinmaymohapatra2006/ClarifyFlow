"""Authenticated API, E2E Section 43 acceptance, concurrency, fallback, and Supabase tests."""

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
    SupabaseClarificationStore,
    get_clarification_flight_coordinator,
    get_clarification_store,
)
from app.db.dependencies import get_project_repository
from app.db.memory import InMemoryProjectRepository
from app.main import create_app
from app.providers import (
    AIProviderKind,
    AIProviderManager,
    GeminiProvider,
    GroqProvider,
    MockProvider,
)
from app.providers.dependencies import get_ai_provider_manager
from app.schemas.ambiguity import Engine3HandoffPayload
from app.schemas.clarification import ClarificationRunResult
from app.schemas.enums import (
    PriorityLevel,
)
from app.services.ambiguity_service import (
    InMemoryAmbiguityRunStore,
    get_ambiguity_run_store,
)
from app.services.clarification_service import ClarificationService
from app.services.extraction_service import (
    InMemoryExtractionRunStore,
    get_extraction_run_store,
)


def _mock_manager_for(
    *,
    extraction_payload: dict | None = None,
    ambiguity_payload: dict | None = None,
    clarification_payload: dict | None = None,
    scenario: str = "success",
) -> AIProviderManager:
    fixtures: dict[str, dict] = {}
    if extraction_payload is not None:
        fixtures["requirement_extraction"] = extraction_payload
    if ambiguity_payload is not None:
        fixtures["ambiguity_detection"] = ambiguity_payload
    if clarification_payload is not None:
        fixtures["clarification_generation"] = clarification_payload
    mock = MockProvider(scenario=scenario, fixtures=fixtures)  # type: ignore[arg-type]
    return AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
        base_backoff_seconds=0.0,
    )


def _seed_clothing_store_project(client: TestClient) -> tuple[str, list[str]]:
    res = client.post(
        "/api/projects",
        json={
            "title": "Clothing E-commerce Website",
            "description": "Online retail clothing store.",
            "category": "website_development",
            "sources": [
                {
                    "source_type": "written_message",
                    "content": (
                        "I need a modern online clothing store. Customers should be able to "
                        "browse products, search for clothes, and pay online. The website must "
                        "work on mobile devices. I will provide product photographs. "
                        "We do not need a loyalty program."
                    ),
                    "entered_by": "client",
                    "client_confirmation": "client_stated",
                    "evidence_origin": "client_direct",
                },
                {
                    "source_type": "phone_call_notes",
                    "title": "Discovery Call",
                    "content": (
                        "The client mentioned five main pages. They have not selected a "
                        "payment gateway. Discount coupons might be added later. They want the "
                        "website completed ASAP."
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
    data = res.json()
    return data["project_id"], [s["source_id"] for s in data["sources"]]


def _run_engines_1_and_2(client: TestClient, pid: str, sids: list[str]) -> None:
    mgr = _mock_manager_for(
        extraction_payload={
            "candidates": [
                {
                    "title": "Modern clothing store",
                    "description": "Build a modern online clothing store.",
                    "extraction_category": "project_objective",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [
                        {"source_id": sids[0], "quoted_text": "modern online clothing store"}
                    ],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Online payments",
                    "description": "Customers pay online.",
                    "extraction_category": "functional",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sids[0], "quoted_text": "pay online"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "No loyalty program",
                    "description": "Loyalty program is excluded.",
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
                    "description": "Initial call mentioned five main pages.",
                    "extraction_category": "deliverable",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sids[1], "quoted_text": "five main pages"}],
                    "is_potential_conflict": True,
                    "conflict_note": "Five vs six pages",
                },
                {
                    "title": "ASAP completion timeline",
                    "description": "Website completed ASAP.",
                    "extraction_category": "timeline",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sids[1], "quoted_text": "completed ASAP"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Discount coupons might be added later",
                    "description": "Tentative discount coupon feature.",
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
                    "description": "Follow-up email expects six main pages.",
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
    )
    client.app.dependency_overrides[get_ai_provider_manager] = lambda: mgr  # type: ignore[union-attr]
    ext_res = client.post(f"/api/projects/{pid}/extract")
    assert ext_res.status_code == 200
    amb_res = client.post(f"/api/projects/{pid}/analyze-ambiguity")
    assert amb_res.status_code == 200


def test_section43_e2e_clarification_ownership_response_and_security(client: TestClient) -> None:
    pid, sids = _seed_clothing_store_project(client)

    # Requires Engine 2 first -> 422
    no_amb = client.post(f"/api/projects/{pid}/clarifications/generate")
    assert no_amb.status_code == 422
    assert no_amb.json()["error"]["code"] == "AMBIGUITY_ANALYSIS_REQUIRED"

    _run_engines_1_and_2(client, pid, sids)

    gen = client.post(f"/api/projects/{pid}/clarifications/generate")
    assert gen.status_code == 200
    run = gen.json()
    assert run["project_id"] == pid
    assert run["generation_status"] in {"completed", "completed_with_warnings"}

    q_texts = [q["question_text"].lower() for q in run["questions"]]
    assert run["questions"][0]["priority"] == "blocking"
    assert any("five" in t or "six" in t or "page" in t for t in q_texts)
    assert any("completion date" in t for t in q_texts)
    assert any("payment gateway" in t for t in q_texts)
    assert any("reference websites" in t or "design" in t for t in q_texts)
    for forbidden in (
        "loyalty",
        "order tracking",
        "inventory",
        "product reviews",
        "customer login",
    ):
        assert not any(forbidden in t for t in q_texts)
    assert all(q["approval_state"] == "not_approved" for q in run["questions"])

    q_pages = next(q for q in run["questions"] if "page" in q["question_text"].lower())
    q_payment = next(q for q in run["questions"] if "payment gateway" in q["question_text"].lower())

    # Developer Will Recommend -> awaiting_approval, NEVER approved
    patch_dev = client.patch(
        f"/api/projects/{pid}/clarifications/{q_payment['question_id']}",
        json={
            "decision_option": "developer_proposes",
            "proposal_text": "Recommend Stripe Checkout or Razorpay for client approval.",
            "ready_to_share": True,
        },
    )
    assert patch_dev.status_code == 200
    dev_detail = patch_dev.json()
    assert dev_detail["question"]["decision_owner"] == "developer_proposes"
    assert dev_detail["question"]["approval_state"] == "awaiting_approval"
    assert dev_detail["decision"]["decision_status"] == "awaiting_approval"
    assert dev_detail["decision"]["approval_state"] != "approved"

    # Security: arbitrary approved=true payload injection fails 422
    bad_approve = client.post(
        f"/api/projects/{pid}/clarifications/{q_pages['question_id']}/responses",
        json={
            "decision_option": "client_specifies",
            "response_text": "Six pages",
            "approved": True,
        },
    )
    assert bad_approve.status_code == 422

    # Empty response rejected 422
    empty_resp = client.post(
        f"/api/projects/{pid}/clarifications/{q_pages['question_id']}/responses",
        json={"response_text": "   "},
    )
    assert empty_resp.status_code == 422
    assert empty_resp.json()["error"]["code"] == "EMPTY_CLARIFICATION_RESPONSE"

    # Freelancer-entered client preference note -> preserved as unverified, never auto-approved
    save_note = client.post(
        f"/api/projects/{pid}/clarifications/{q_pages['question_id']}/responses",
        json={
            "decision_option": "client_specifies",
            "response_text": "The client mentioned that they prefer six pages.",
            "response_source_type": "phone_call_notes",
            "provided_by_client_directly": False,
        },
    )
    assert save_note.status_code == 201
    note_data = save_note.json()
    assert note_data["response"]["client_confirmation"] == "unverified"
    assert note_data["response"]["approval_state"] == "not_approved"
    assert note_data["question"]["status"] == "answered"
    assert note_data["decision"]["decision_owner"] == "client_decides"

    # Lightweight wording edit preserves original_question_text
    edit_res = client.patch(
        f"/api/projects/{pid}/clarifications/{q_pages['question_id']}",
        json={"question_text": "Should we scope five or six main website pages for launch?"},
    )
    assert edit_res.status_code == 200
    assert edit_res.json()["question"]["original_question_text"] == q_pages["question_text"]

    # Stale source change marks GET stale and preserves recorded responses
    src_patch = client.patch(
        f"/api/projects/{pid}/sources/{sids[0]}",
        json={"content": "I need an online clothing store with live chat and six pages."},
    )
    assert src_patch.status_code == 200

    stale_gen = client.post(f"/api/projects/{pid}/clarifications/generate")
    assert stale_gen.status_code == 409
    assert stale_gen.json()["error"]["code"] == "STALE_AMBIGUITY_INPUT"

    stale_get = client.get(f"/api/projects/{pid}/clarifications")
    assert stale_get.status_code == 200
    assert stale_get.json()["is_stale"] is True
    assert stale_get.json()["generation_status"] == "stale"
    assert len(stale_get.json()["responses"]) == 1


def test_cross_user_isolation_and_provider_error_handling() -> None:
    settings = Settings(environment="test")
    repo = InMemoryProjectRepository()
    ext_store = InMemoryExtractionRunStore()
    amb_store = InMemoryAmbiguityRunStore()
    clr_store = InMemoryClarificationStore()
    flights = ClarificationFlightCoordinator()
    active_user = AuthenticatedUser(user_id="user-alice", email="alice@example.com")

    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_project_repository] = lambda: repo
    app.dependency_overrides[get_extraction_run_store] = lambda: ext_store
    app.dependency_overrides[get_ambiguity_run_store] = lambda: amb_store
    app.dependency_overrides[get_clarification_store] = lambda: clr_store
    app.dependency_overrides[get_clarification_flight_coordinator] = lambda: flights
    app.dependency_overrides[get_current_user] = lambda: active_user
    client = TestClient(app, raise_server_exceptions=False)

    created = client.post(
        "/api/projects",
        json={
            "title": "Alice Private Project",
            "category": "website_development",
            "sources": [{"source_type": "written_message", "content": "Build a modern fast site."}],
        },
    ).json()
    pid = created["project_id"]
    sid = created["sources"][0]["source_id"]

    # Seed E1 & E2 cleanly
    good_mgr = _mock_manager_for(
        extraction_payload={
            "candidates": [
                {
                    "title": "Modern fast site",
                    "description": "Build modern fast website.",
                    "extraction_category": "project_objective",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sid, "quoted_text": "Build a modern fast site"}],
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
    )
    app.dependency_overrides[get_ai_provider_manager] = lambda: good_mgr
    assert client.post(f"/api/projects/{pid}/extract").status_code == 200
    assert client.post(f"/api/projects/{pid}/analyze-ambiguity").status_code == 200

    # Timeout -> 503
    app.dependency_overrides[get_ai_provider_manager] = lambda: _mock_manager_for(
        scenario="timeout"
    )
    assert client.post(f"/api/projects/{pid}/clarifications/generate").status_code == 503

    # Succeed as Alice
    app.dependency_overrides[get_ai_provider_manager] = lambda: good_mgr
    ok_res = client.post(f"/api/projects/{pid}/clarifications/generate")
    assert ok_res.status_code == 200
    qid = ok_res.json()["questions"][0]["question_id"]

    # Switch caller to Bob -> 404 on every Engine 3 route
    active_user = AuthenticatedUser(user_id="user-bob", email="bob@example.com")
    assert client.post(f"/api/projects/{pid}/clarifications/generate").status_code == 404
    assert client.get(f"/api/projects/{pid}/clarifications").status_code == 404
    assert client.get(f"/api/projects/{pid}/clarifications/{qid}").status_code == 404
    assert (
        client.patch(
            f"/api/projects/{pid}/clarifications/{qid}", json={"ready_to_share": True}
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/projects/{pid}/clarifications/{qid}/responses",
            json={"response_text": "Steal access"},
        ).status_code
        == 404
    )


def test_engine3_gemini_timeout_fallback_to_groq_mock_transport() -> None:
    def failing_gemini(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Gemini timed out", request=request)

    def working_groq(request: httpx.Request) -> httpx.Response:
        content = json.dumps(
            {
                "questions": [
                    {
                        "related_issue_ids": ["REQ-1"],
                        "question_text": "What completion date are you aiming for?",
                        "reason": "ASAP deadline is unspecified.",
                        "question_type": "ambiguity_resolution",
                        "question_group": "timeline",
                        "priority": "important",
                        "developer_can_recommend": False,
                        "suggested_ownership_options": ["client_specifies", "decide_later"],
                    }
                ],
                "warnings": [],
            }
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 90, "completion_tokens": 55, "total_tokens": 145},
            },
        )

    gemini = GeminiProvider(
        api_key="fake-gemini-key",
        model_id="gemini-2.5-flash",
        transport=httpx.MockTransport(failing_gemini),
    )
    groq = GroqProvider(
        api_key="fake-groq-key",
        model_id="meta-llama/llama-4-scout-17b-16e-instruct",
        transport=httpx.MockTransport(working_groq),
    )
    mgr = AIProviderManager(
        providers={AIProviderKind.GEMINI: gemini, AIProviderKind.GROQ: groq},
        primary_provider=AIProviderKind.GEMINI,
        fallback_provider=AIProviderKind.GROQ,
        enable_fallback=True,
        max_retries=0,
        base_backoff_seconds=0.0,
    )

    from app.engines.clarification import ClarificationInput, ClarificationIntelligenceEngine
    from app.schemas.ambiguity import Engine3UnresolvedIssue
    from app.schemas.enums import RequirementClassification

    handoff = Engine3HandoffPayload(
        project_id="proj-fb",
        project_category="website_development",
        analysis_id="amb-fb",
        extraction_run_id="ext-fb",
        source_fingerprint="fp-fb",
        unresolved_issues=[
            Engine3UnresolvedIssue(
                issue_id="REQ-1",
                project_id="proj-fb",
                analysis_run_id="amb-fb",
                issue_category="unclear_requirement",
                classification_context=RequirementClassification.UNCLEAR,
                title="ASAP timeline",
                explanation="ASAP deadline lacks concrete target date.",
                priority=PriorityLevel.IMPORTANT,
                priority_reason="Important schedule clarification.",
                related_requirement_ids=["REQ-1"],
                source_ids=["SRC-1"],
                evidence_ids=["EVD-1"],
            )
        ],
    )

    output = asyncio.run(
        ClarificationIntelligenceEngine(mgr).run(
            ClarificationInput(project_id="proj-fb", ambiguity_handoff=handoff)
        )
    )
    assert output.provider == AIProviderKind.GROQ
    assert output.fallback_used is True
    assert len(output.questions) == 1
    assert "completion date" in output.questions[0].question_text.lower()

    # Verify both Gemini and Groq strict schemas compile cleanly for Engine 3
    from app.providers.structured_output import (
        to_gemini_response_schema,
        to_groq_strict_json_schema,
    )
    from app.schemas.clarification import LLMClarificationResponse

    assert to_gemini_response_schema(LLMClarificationResponse)["type"] == "OBJECT"
    assert to_groq_strict_json_schema(LLMClarificationResponse)["additionalProperties"] is False


def test_engine3_migration_sql_and_supabase_store_rls_contract() -> None:
    sql_path = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "0002_engine3_clarifications_and_decisions.sql"
    )
    sql = sql_path.read_text(encoding="utf-8").lower()
    for tbl in (
        "public.clarification_runs",
        "public.clarification_questions",
        "public.decision_records",
        "public.clarification_responses",
    ):
        assert f"create table if not exists {tbl}" in sql
        assert f"alter table {tbl} enable row level security" in sql
        assert f"alter table {tbl} force row level security" in sql
    assert "owner_id = auth.uid()" in sql
    assert "chk_deferred_decision_not_approved" in sql
    assert "chk_response_never_auto_approved" in sql
    assert "trg_project_sources_mark_clarifications_stale" in sql

    calls: list[tuple[str, str]] = []
    now = datetime.now(UTC)

    def postgrest_handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        assert request.headers["Authorization"] == "Bearer user-jwt-123"
        if request.method == "POST" and request.url.path.endswith("/clarification_runs"):
            return httpx.Response(201)
        if request.method == "POST" and request.url.path.endswith("/clarification_questions"):
            return httpx.Response(201)
        if request.method == "POST" and request.url.path.endswith("/decision_records"):
            return httpx.Response(201)
        if request.method == "GET" and request.url.path.endswith("/clarification_runs"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "clr_supa",
                        "project_id": "proj_supa",
                        "analysis_run_id": "amb_1",
                        "extraction_run_id": "ext_1",
                        "project_category": "website_development",
                        "generation_status": "completed",
                        "source_fingerprint": "fp_1",
                        "source_revisions": {"SRC-1": 1},
                        "is_stale": False,
                        "provider": "mock",
                        "model": "mock-deterministic-v1",
                        "prompt_version": "clarification-v1",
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
        if request.method == "GET" and request.url.path.endswith("/clarification_questions"):
            return httpx.Response(200, json=[])
        if request.method == "GET" and request.url.path.endswith("/decision_records"):
            return httpx.Response(200, json=[])
        if request.method == "GET" and request.url.path.endswith("/clarification_responses"):
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    store = SupabaseClarificationStore(
        supabase_url="https://demo.supabase.co",
        publishable_key="sb_publishable_demo",
        access_token="user-jwt-123",
        transport=httpx.MockTransport(postgrest_handler),
    )

    sample_run = ClarificationRunResult(
        clarification_run_id="clr_supa",
        project_id="proj_supa",
        project_category="website_development",
        analysis_run_id="amb_1",
        extraction_run_id="ext_1",
        generation_status="completed",
        source_fingerprint="fp_1",
        source_revisions={"SRC-1": 1},
        provider=AIProviderKind.MOCK,
        model="mock-deterministic-v1",
        prompt_version="clarification-v1",
        storage_mode="supabase",
        created_at=now,
        updated_at=now,
    )

    async def verify_supa() -> None:
        await store.save_run("alice", sample_run)
        loaded = await store.get_latest_run("alice", "proj_supa")
        assert loaded is not None
        assert loaded.clarification_run_id == "clr_supa"
        assert loaded.storage_mode == "supabase"

    asyncio.run(verify_supa())
    assert ("POST", "/rest/v1/clarification_runs") in calls
    assert ("GET", "/rest/v1/clarification_runs") in calls


def test_single_flight_dedup_prevents_duplicate_ai_calls() -> None:
    call_count = 0

    def on_call(_req) -> None:
        nonlocal call_count
        call_count += 1

    class SlowMockProvider(MockProvider):
        async def generate_structured(self, request, response_model):  # type: ignore[override]
            await asyncio.sleep(0.05)
            return await super().generate_structured(request, response_model)

    mock = SlowMockProvider(
        fixtures={"clarification_generation": {"questions": [], "warnings": []}},
        on_call=on_call,
    )
    mgr = AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
    )
    repo = InMemoryProjectRepository()
    ext_store = InMemoryExtractionRunStore()
    amb_store = InMemoryAmbiguityRunStore()
    clr_store = InMemoryClarificationStore()
    flights = ClarificationFlightCoordinator()
    svc = ClarificationService(
        repository=repo,
        extraction_run_store=ext_store,
        ambiguity_run_store=amb_store,
        clarification_store=clr_store,
        provider_manager=mgr,
        flight_coordinator=flights,
    )

    from app.engines.extraction_prep import compute_source_fingerprint
    from app.schemas import Project, SourceRecord, SourceType, WorkflowStatus
    from app.schemas.ambiguity import (
        AmbiguityAnalysisResult,
        AmbiguityAnalysisSummary,
        RequirementAssessment,
    )
    from app.schemas.enums import RequirementClassification, ScopeType
    from app.schemas.extraction import ExtractionCategory, StatedActor

    now = datetime.now(UTC)
    src = SourceRecord(
        source_id="SRC-1",
        project_id="proj-sf",
        source_type=SourceType.WRITTEN_MESSAGE,
        content="Modern site asap.",
        entered_by="client",
        created_at=now,
    )
    proj = Project(
        project_id="proj-sf",
        owner_id="alice",
        title="Concurrent Test",
        category="website_development",
        created_at=now,
        updated_at=now,
        workflow_status=WorkflowStatus.READY_FOR_ANALYSIS,
        sources=[src],
    )
    fp = compute_source_fingerprint([src])
    amb = AmbiguityAnalysisResult(
        analysis_id="amb-sf",
        project_id="proj-sf",
        project_category="website_development",
        extraction_run_id="ext-sf",
        analysis_status="completed",
        source_fingerprint=fp,
        source_revisions={"SRC-1": 1},
        provider=AIProviderKind.MOCK,
        model="mock-deterministic-v1",
        prompt_version="ambiguity-v2",
        assessments=[
            RequirementAssessment(
                requirement_id="REQ-1",
                project_id="proj-sf",
                title="Modern website asap",
                description="Modern website needed asap.",
                extraction_category=ExtractionCategory.TIMELINE,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.CLIENT,
                classification=RequirementClassification.UNCLEAR,
                reason="ASAP is subjective.",
                priority=PriorityLevel.IMPORTANT,
                priority_reason="Important schedule clarification.",
                source_ids=["SRC-1"],
            )
        ],
        summary=AmbiguityAnalysisSummary(total_requirements=1, unclear_count=1, important_count=1),
        created_at=now,
    )

    async def verify_concurrent() -> None:
        await repo.create_project(proj)
        await amb_store.save_run("alice", amb)
        res1, res2 = await asyncio.gather(
            svc.generate_for_project("proj-sf", owner_id="alice"),
            svc.generate_for_project("proj-sf", owner_id="alice"),
        )
        assert call_count == 1
        assert res1.clarification_run_id == res2.clarification_run_id
        assert res2.reused_in_flight is True

    asyncio.run(verify_concurrent())
