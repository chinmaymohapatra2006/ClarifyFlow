"""Prompt 20 Section 66 Official Synthetic Demo E2E Acceptance Test (Clothing E-commerce)."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.db.brief_store import (
    BriefFlightCoordinator,
    InMemoryBriefStore,
    get_brief_flight_coordinator,
    get_brief_store,
    get_in_memory_brief_store,
)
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
    get_in_memory_reconciliation_store,
    get_reconciliation_flight_coordinator,
    get_reconciliation_store,
)
from app.main import create_app
from app.orchestration.workflow_ledger import InMemoryWorkflowLedger, get_workflow_ledger
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.providers.dependencies import get_ai_provider_manager
from app.services.ambiguity_service import InMemoryAmbiguityRunStore, get_ambiguity_run_store
from app.services.extraction_service import InMemoryExtractionRunStore, get_extraction_run_store


def test_section66_clothing_ecommerce_complete_demo_acceptance() -> None:
    repo = InMemoryProjectRepository()
    ext_store = InMemoryExtractionRunStore()
    amb_store = InMemoryAmbiguityRunStore()
    clar_store = InMemoryClarificationStore()
    clar_flights = ClarificationFlightCoordinator()
    rec_store = InMemoryReconciliationStore()
    rec_flights = ReconciliationFlightCoordinator()
    brief_store = InMemoryBriefStore()
    brief_flights = BriefFlightCoordinator()
    ledger = InMemoryWorkflowLedger()

    settings = Settings(
        environment="test",
        storage_backend="supabase",
        supabase_url="https://demo.supabase.co",
        supabase_publishable_key="sb_pub_demo",
        cors_origins=["https://clarifyflow.example.com"],
    )
    app = create_app(settings)
    identity = {"user_id": "freelancer-a", "token": "jwt-a"}

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=identity["user_id"],
        email="freelancer@example.com",
        access_token=identity["token"],
    )
    app.dependency_overrides[get_project_repository] = lambda: repo
    app.dependency_overrides[get_extraction_run_store] = lambda: ext_store
    app.dependency_overrides[get_ambiguity_run_store] = lambda: amb_store
    app.dependency_overrides[get_clarification_store] = lambda: clar_store
    app.dependency_overrides[get_clarification_flight_coordinator] = lambda: clar_flights
    app.dependency_overrides[get_reconciliation_store] = lambda: rec_store
    app.dependency_overrides[get_in_memory_reconciliation_store] = lambda: rec_store
    app.dependency_overrides[get_reconciliation_flight_coordinator] = lambda: rec_flights
    app.dependency_overrides[get_brief_store] = lambda: brief_store
    app.dependency_overrides[get_in_memory_brief_store] = lambda: brief_store
    app.dependency_overrides[get_brief_flight_coordinator] = lambda: brief_flights
    app.dependency_overrides[get_workflow_ledger] = lambda: ledger

    client = TestClient(app, raise_server_exceptions=False)
    timings_ms: dict[str, float] = {}

    # 1-5: Create project and add official 3 synthetic sources
    t0 = time.perf_counter()
    create_res = client.post(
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
                    "entered_by": "client",
                    "client_confirmation": "client_stated",
                    "evidence_origin": "client_direct",
                }
            ],
        },
    )
    assert create_res.status_code == 201
    proj = create_res.json()
    pid = proj["project_id"]
    s1_id = proj["sources"][0]["source_id"]

    s2 = client.post(
        f"/api/projects/{pid}/sources",
        json={
            "source_type": "phone_call_notes",
            "title": "Discovery Call Notes",
            "content": (
                "The client mentioned five main pages. They have not selected a payment gateway. "
                "Discount coupons might be added later. The website should be completed ASAP."
            ),
            "entered_by": "freelancer",
        },
    )
    assert s2.status_code == 201
    s2_json = s2.json()
    assert s2_json["evidence_origin"] == "freelancer_meeting_notes"
    assert s2_json["client_confirmation"] == "unverified"
    s2_id = s2_json["source_id"]

    s3 = client.post(
        f"/api/projects/{pid}/sources",
        json={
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
    )
    assert s3.status_code == 201
    s3_id = s3.json()["source_id"]
    timings_ms["project_and_3_sources"] = (time.perf_counter() - t0) * 1000

    # 6: Verify source persistence
    assert len(client.get(f"/api/projects/{pid}/sources").json()) == 3

    # Configure deterministic Engine 1-3 AI fixtures grounded in actual source IDs
    mock_provider = MockProvider(
        scenario="success",
        fixtures={
            "requirement_extraction": {
                "candidates": [
                    {
                        "title": "Online clothing store",
                        "description": "Build an online store where customers browse products.",
                        "extraction_category": "project_objective",
                        "scope_type": "positive_requirement",
                        "stated_actor": "developer",
                        "evidence": [
                            {"source_id": s1_id, "quoted_text": "browse products"}
                        ],
                        "is_potential_conflict": False,
                        "conflict_note": None,
                    },
                    {
                        "title": "Product search",
                        "description": "Allow customers to search for clothing.",
                        "extraction_category": "functional",
                        "scope_type": "positive_requirement",
                        "stated_actor": "developer",
                        "evidence": [
                            {"source_id": s1_id, "quoted_text": "search for clothing"}
                        ],
                        "is_potential_conflict": False,
                        "conflict_note": None,
                    },
                    {
                        "title": "Online payments",
                        "description": "Support online customer payments.",
                        "extraction_category": "functional",
                        "scope_type": "positive_requirement",
                        "stated_actor": "developer",
                        "evidence": [
                            {"source_id": s1_id, "quoted_text": "make online payments"}
                        ],
                        "is_potential_conflict": False,
                        "conflict_note": None,
                    },
                    {
                        "title": "Mobile device compatibility",
                        "description": "Website must work on mobile devices.",
                        "extraction_category": "non_functional",
                        "scope_type": "positive_requirement",
                        "stated_actor": "developer",
                        "evidence": [
                            {"source_id": s1_id, "quoted_text": "work on mobile devices"}
                        ],
                        "is_potential_conflict": False,
                        "conflict_note": None,
                    },
                    {
                        "title": "Client-provided product photographs",
                        "description": "Client will provide product photographs.",
                        "extraction_category": "responsibility",
                        "scope_type": "positive_requirement",
                        "stated_actor": "client",
                        "evidence": [
                            {
                                "source_id": s1_id,
                                "quoted_text": "I will provide product photographs",
                            }
                        ],
                        "is_potential_conflict": False,
                        "conflict_note": None,
                    },
                    {
                        "title": "No loyalty program",
                        "description": "Loyalty program explicitly excluded from scope.",
                        "extraction_category": "exclusion",
                        "scope_type": "explicit_exclusion",
                        "stated_actor": "client",
                        "evidence": [
                            {
                                "source_id": s1_id,
                                "quoted_text": "We do not need a loyalty program",
                            }
                        ],
                        "is_potential_conflict": False,
                        "conflict_note": None,
                    },
                    {
                        "title": "Five main pages",
                        "description": "Call notes state five main pages.",
                        "extraction_category": "deliverable",
                        "scope_type": "positive_requirement",
                        "stated_actor": "developer",
                        "evidence": [{"source_id": s2_id, "quoted_text": "five main pages"}],
                        "is_potential_conflict": True,
                        "conflict_note": "Five vs six pages",
                    },
                    {
                        "title": "Discount coupons might be added later",
                        "description": "Tentative discount coupons idea.",
                        "extraction_category": "tentative",
                        "scope_type": "tentative_idea",
                        "stated_actor": "unspecified",
                        "evidence": [
                            {
                                "source_id": s2_id,
                                "quoted_text": "Discount coupons might be added later",
                            }
                        ],
                        "is_potential_conflict": False,
                        "conflict_note": None,
                    },
                    {
                        "title": "ASAP completion timeline",
                        "description": "Complete ASAP.",
                        "extraction_category": "timeline",
                        "scope_type": "positive_requirement",
                        "stated_actor": "developer",
                        "evidence": [
                            {"source_id": s2_id, "quoted_text": "completed ASAP"}
                        ],
                        "is_potential_conflict": False,
                        "conflict_note": None,
                    },
                    {
                        "title": "Six main pages",
                        "description": "Follow-up email expects six main pages instead of five.",
                        "extraction_category": "deliverable",
                        "scope_type": "positive_requirement",
                        "stated_actor": "developer",
                        "evidence": [
                            {
                                "source_id": s3_id,
                                "quoted_text": "six main pages instead of five",
                            }
                        ],
                        "is_potential_conflict": True,
                        "conflict_note": "Five vs six pages",
                    },
                    {
                        "title": "Contact form",
                        "description": "Include a contact form in the initial scope.",
                        "extraction_category": "functional",
                        "scope_type": "positive_requirement",
                        "stated_actor": "developer",
                        "evidence": [
                            {"source_id": s3_id, "quoted_text": "Include a contact form"}
                        ],
                        "is_potential_conflict": False,
                        "conflict_note": None,
                    },
                ],
                "warnings": [],
            },
            "ambiguity_detection": {
                "assessments": [],
                "missing_decisions": [],
                "conflicts": [],
                "warnings": [],
            },
            "clarification_generation": {"questions": [], "warnings": []},
            "clarification_reconciliation": {
                "completeness": "complete",
                "addresses_question": True,
                "interpreted_facts": [
                    {"field": "page_count", "value": "Six main pages confirmed in notes"}
                ],
                "remaining_uncertainties": [],
                "detected_conflicts": [],
                "follow_up_questions": [],
                "cross_question_matches": [],
                "proposed_changes": [],
                "suggested_decision_owner": "client_decides",
                "warnings": [],
            },
        },
    )
    mgr = AIProviderManager(
        providers={AIProviderKind.MOCK: mock_provider},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
        max_retries=0,
        base_backoff_seconds=0.0,
    )
    app.dependency_overrides[get_ai_provider_manager] = lambda: mgr

    # 7-8: Run Engine 1 & verify evidence traceability
    t1 = time.perf_counter()
    ext_res = client.post(f"/api/projects/{pid}/extract")
    timings_ms["engine1_extract"] = (time.perf_counter() - t1) * 1000
    assert ext_res.status_code == 200
    ext = ext_res.json()
    assert len(ext["candidates"]) == 11
    assert all(c["has_valid_evidence"] for c in ext["candidates"])
    assert all(c["approval_state"] == "not_approved" for c in ext["candidates"])

    # 9-12: Run Engine 2 & inspect confirmed, unclear, missing decisions, and conflicts
    t2 = time.perf_counter()
    amb_res = client.post(f"/api/projects/{pid}/analyze-ambiguity")
    timings_ms["engine2_analyze"] = (time.perf_counter() - t2) * 1000
    assert amb_res.status_code == 200
    amb = amb_res.json()
    assert amb["summary"]["confirmed_count"] >= 4
    assert amb["summary"]["unclear_count"] >= 1
    assert amb["summary"]["missing_count"] >= 1
    assert amb["summary"]["conflict_count"] >= 1
    assert any(
        "payment" in m["title"].lower() for m in amb["missing_decisions"]
    )
    assert all(
        "loyalty" not in m["title"].lower() for m in amb["missing_decisions"]
    )

    # 13-16: Run Engine 3, set Decision Ownership (developer_proposes), & record answer
    t3 = time.perf_counter()
    clar_res = client.post(f"/api/projects/{pid}/clarifications/generate", json={})
    timings_ms["engine3_clarify"] = (time.perf_counter() - t3) * 1000
    assert clar_res.status_code == 200
    questions = clar_res.json()["questions"]
    assert len(questions) >= 3

    q_pay = next(q for q in questions if "payment gateway" in q["question_text"].lower())
    q_pages = next(q for q in questions if "page" in q["question_text"].lower())

    dev_prop = client.patch(
        f"/api/projects/{pid}/clarifications/{q_pay['question_id']}",
        json={
            "decision_option": "developer_proposes",
            "proposal_text": "Recommend Stripe Checkout for online card & wallet payments.",
        },
    )
    assert dev_prop.status_code == 200
    assert dev_prop.json()["question"]["approval_state"] == "awaiting_approval"
    assert dev_prop.json()["question"]["approval_state"] != "approved"
    assert dev_prop.json()["decision"]["decision_owner"] == "developer_proposes"

    # 17-18: Record synthetic answer on page count + run reconciliation & accept draft
    ans_res = client.post(
        f"/api/projects/{pid}/clarifications/{q_pages['question_id']}/responses",
        json={
            "decision_option": "client_specifies",
            "response_text": (
                "The client mentioned that the current website should use six main pages."
            ),
            "response_source_type": "phone_call_notes",
            "provided_by_client_directly": False,
        },
    )
    assert ans_res.status_code == 201
    assert ans_res.json()["response"]["approval_state"] == "not_approved"
    assert ans_res.json()["response"]["provided_by_client_directly"] is False

    t_rec = time.perf_counter()
    rec_res = client.post(
        f"/api/projects/{pid}/clarifications/{q_pages['question_id']}/reconcile",
        json={},
    )
    timings_ms["engine3_reconcile"] = (time.perf_counter() - t_rec) * 1000
    assert rec_res.status_code == 200

    # 19-23: Generate Engine 4 brief & validate scope/deliverables separation
    t4 = time.perf_counter()
    brf_res = client.post(f"/api/projects/{pid}/briefs/generate", json={})
    timings_ms["engine4_brief"] = (time.perf_counter() - t4) * 1000
    assert brf_res.status_code == 200
    brief = brf_res.json()
    bid = brief["brief_id"]
    assert brief["approval_state"] == "not_approved"
    assert brief["confirmed_deliverables"] == []  # No formally approved client deliverables
    assert len(brief["preliminary_deliverables"]) >= 1
    assert any("loyalty" in ex["title"].lower() for ex in brief["explicit_exclusions"])
    assert any("coupon" in t["title"].lower() for t in brief["tentative_future_scope"])
    assert any(
        "photograph" in c["statement"].lower() for c in brief["client_responsibilities"]
    )
    assert len(brief["unresolved_decisions"]) >= 1

    # 24-28: Edit permitted narrative, save, reload, & verify persistence + non-approval
    patch_brf = client.patch(
        f"/api/projects/{pid}/briefs/{bid}",
        json={
            "expected_revision": 1,
            "overview": "Updated draft overview for Clothing E-commerce Website.",
        },
    )
    assert patch_brf.status_code == 200
    reloaded = client.get(f"/api/projects/{pid}/briefs").json()
    assert reloaded["latest_brief"]["revision"] == 2
    assert (
        reloaded["latest_brief"]["overview"]
        == "Updated draft overview for Clothing E-commerce Website."
    )
    assert reloaded["latest_brief"]["approval_state"] == "not_approved"

    # 29: Source modification triggers stale markers without silent deletion
    src_patch = client.patch(
        f"/api/projects/{pid}/sources/{s3_id}",
        json={
            "content": "We now expect six main pages and a newsletter signup box.",
            "expected_revision": 1,
        },
    )
    assert src_patch.status_code == 200
    wf_stale = client.get(f"/api/projects/{pid}/workflow").json()
    assert wf_stale["brief_approval_state"] == "not_approved"
    assert any(st["is_stale"] for st in wf_stale["stages"])
    assert client.get(f"/api/projects/{pid}/extract/latest").json()["is_stale"] is True
    assert client.get(f"/api/projects/{pid}/briefs").json()["is_stale"] is True

    # 30: Cross-user isolation check (User B cannot access User A's project or brief)
    identity["user_id"] = "user-b"
    identity["token"] = "jwt-b"
    assert client.get(f"/api/projects/{pid}").status_code == 404
    assert client.get(f"/api/projects/{pid}/briefs/{bid}").status_code == 404
    assert client.get(f"/api/projects/{pid}/workflow").status_code == 404

    print("SECTION66_E2E_TIMINGS_MS", timings_ms)
