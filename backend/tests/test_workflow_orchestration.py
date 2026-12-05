"""Cross-engine orchestration, transition, concurrency, auth, & E2E tests (Prompt 16)."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.exceptions import AppError
from app.orchestration.workflow_ledger import InMemoryWorkflowLedger, validate_stage_transition
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.providers.dependencies import get_ai_provider_manager
from fixtures.workflow_eval import evaluate_workflow_dataset


def _make_mgr(
    candidates: list[dict[str, object]],
    *,
    scenario: str = "success",
) -> AIProviderManager:
    fixtures: dict[str, object] = {
        "requirement_extraction": {"candidates": candidates, "warnings": []},
        "ambiguity_detection": {
            "assessments": [],
            "missing_decisions": [],
            "conflicts": [],
            "warnings": [],
        },
        "clarification_generation": {"questions": [], "warnings": []},
    }
    mock = MockProvider(scenario=scenario, fixtures=fixtures)  # type: ignore[arg-type]
    return AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
        max_retries=0,
        base_backoff_seconds=0.0,
    )


def test_workflow_transition_guard_rejects_illegal_transitions() -> None:
    validate_stage_transition("not_started", "ready")
    validate_stage_transition("ready", "running")
    validate_stage_transition("running", "completed")
    validate_stage_transition("failed", "running")
    validate_stage_transition("completed", "stale")
    validate_stage_transition("stale", "running")

    with pytest.raises(AppError) as exc:
        validate_stage_transition("blocked", "completed")
    assert exc.value.code == "INVALID_STAGE_TRANSITION"
    assert exc.value.status_code == 409

    with pytest.raises(AppError):
        validate_stage_transition("not_started", "running")


def test_workflow_ledger_prevents_incompatible_concurrent_runs_and_preserves_failures() -> None:
    async def verify() -> None:
        ledger = InMemoryWorkflowLedger()
        op1 = await ledger.try_start_operation(
            owner_id="alice",
            project_id="P-LOCK",
            stage="extraction",
            source_fingerprint="fp1",
        )
        # Same stage + same fingerprint coalesces cleanly
        op_same = await ledger.try_start_operation(
            owner_id="alice",
            project_id="P-LOCK",
            stage="extraction",
            source_fingerprint="fp1",
        )
        assert op_same == op1

        # Different stage while extraction is running is rejected safely
        with pytest.raises(AppError) as err:
            await ledger.try_start_operation(
                owner_id="alice",
                project_id="P-LOCK",
                stage="analysis",
                source_fingerprint="fp1",
            )
        assert err.value.code == "CONCURRENT_WORKFLOW_OPERATION"
        assert err.value.status_code == 409

        await ledger.complete_operation(
            owner_id="alice",
            project_id="P-LOCK",
            op_id=op1,
            stage="extraction",
            actual_run_id="EXT-OK",
            provider="mock",
            model="mock-v1",
        )

        # Now start analysis and fail it; ledger records failure cleanly & unlocks stage
        op2 = await ledger.try_start_operation(
            owner_id="alice",
            project_id="P-LOCK",
            stage="analysis",
            source_fingerprint="fp1",
            upstream_run_id="EXT-OK",
        )
        await ledger.fail_operation(
            owner_id="alice",
            project_id="P-LOCK",
            op_id=op2,
            error_code="PROVIDER_UNAVAILABLE",
            error_message="Temporary outage.",
        )
        assert await ledger.get_active_operation(owner_id="alice", project_id="P-LOCK") is None
        recent = await ledger.get_recent_runs(owner_id="alice", project_id="P-LOCK")
        assert len(recent) == 2
        assert recent[0].status == "failed"
        assert recent[1].run_id == "EXT-OK"

    asyncio.run(verify())


def test_api_sequential_clothing_store_workflow_invalid_transitions_and_isolation(
    client: TestClient,
) -> None:
    empty_mgr = _make_mgr([])
    client.app.dependency_overrides[get_ai_provider_manager] = lambda: empty_mgr  # type: ignore[union-attr]
    try:
        # 1. Empty project -> intake not started, extraction blocked
        empty_proj = client.post(
            "/api/projects",
            json={"title": "Empty Eng", "category": "website_development"},
        ).json()
        epid = empty_proj["project_id"]
        empty_wf = client.get(f"/api/projects/{epid}/workflow")
        assert empty_wf.status_code == 200
        assert empty_wf.json()["current_stage"] == "intake"
        assert empty_wf.json()["stages"][1]["status"] == "blocked"
        assert (
            client.post(f"/api/projects/{epid}/workflow/run-next").json()["error"]["code"]
            == "SOURCES_REQUIRED"
        )

        # 2. Full Section 43 Clothing E-commerce Website with 3 sources
        proj = client.post(
            "/api/projects",
            json={
                "title": "Clothing E-commerce Website",
                "description": "Online store",
                "category": "website_development",
                "sources": [
                    {
                        "source_type": "written_message",
                        "title": "Client Request",
                        "content": (
                            "I want an online clothing store where customers can browse "
                            "products, search for clothing, and make online payments. The website "
                            "must work on mobile devices. I will provide product photographs. "
                            "We do not need a loyalty program."
                        ),
                    },
                    {
                        "source_type": "phone_call_notes",
                        "title": "Call Notes",
                        "content": (
                            "The client mentioned five main pages. They have not selected a "
                            "payment gateway. Discount coupons might be added later. The website "
                            "should be completed ASAP."
                        ),
                    },
                    {
                        "source_type": "email",
                        "title": "Follow-up Email",
                        "content": (
                            "We now expect six main pages instead of five. Include a contact form "
                            "in the initial scope."
                        ),
                    },
                ],
            },
        ).json()
        pid = proj["project_id"]
        sids = [s["source_id"] for s in proj["sources"]]
        clothing_mgr = _make_mgr(
            [
                {
                    "title": "Product browsing and search",
                    "description": "Customers browse and search clothing.",
                    "extraction_category": "functional",
                    "scope_type": "positive_requirement",
                    "stated_actor": "client",
                    "evidence": [{"source_id": sids[0], "quoted_text": "browse products"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Online payments",
                    "description": "Support online payments.",
                    "extraction_category": "functional",
                    "scope_type": "positive_requirement",
                    "stated_actor": "client",
                    "evidence": [{"source_id": sids[0], "quoted_text": "online payments"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "No loyalty program",
                    "description": "Exclude loyalty program.",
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
                    "title": "ASAP timeline",
                    "description": "Completed ASAP.",
                    "extraction_category": "timeline",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sids[1], "quoted_text": "completed ASAP"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Contact form",
                    "description": "Include contact form.",
                    "extraction_category": "functional",
                    "scope_type": "positive_requirement",
                    "stated_actor": "client",
                    "evidence": [{"source_id": sids[2], "quoted_text": "Include a contact form"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
            ]
        )
        client.app.dependency_overrides[get_ai_provider_manager] = lambda: clothing_mgr  # type: ignore[union-attr]
        assert client.post(f"/api/projects/{pid}/intake/complete").status_code == 200

        # Invalid prerequisite skips must fail cleanly (Section 39)
        bad_amb = client.post(
            f"/api/projects/{pid}/workflow/run-next",
            json={"target_stage": "analysis"},
        )
        assert bad_amb.status_code == 422

        bad_brf = client.post(
            f"/api/projects/{pid}/workflow/run-next",
            json={"target_stage": "brief_generation"},
        )
        assert bad_brf.status_code == 422

        # Step 1: Extract (Engine 1)
        s1 = client.post(f"/api/projects/{pid}/workflow/run-next")
        assert s1.status_code == 200
        assert s1.json()["executed_stage"] == "extraction"
        assert s1.json()["workflow"]["brief_approval_state"] == "not_approved"

        # Step 2: Analyze (Engine 2)
        s2 = client.post(f"/api/projects/{pid}/workflow/run-next")
        assert s2.status_code == 200
        assert s2.json()["executed_stage"] == "analysis"

        # Verify Brief IS NOW READY EVEN BEFORE Clarification generation or answers!
        wf_pre_clar = s2.json()["workflow"]
        brf_stage = next(
            st for st in wf_pre_clar["stages"] if st["stage"] == "brief_generation"
        )
        assert brf_stage["ready"] is True

        # Step 3: Clarifications (Engine 3)
        s3 = client.post(f"/api/projects/{pid}/workflow/run-next")
        assert s3.status_code == 200
        assert s3.json()["executed_stage"] == "clarification_generation"

        # Step 4: Brief Generation (Engine 4) while questions remain open
        s4 = client.post(f"/api/projects/{pid}/workflow/run-next")
        assert s4.status_code == 200
        assert s4.json()["executed_stage"] == "brief_generation"
        assert s4.json()["workflow"]["brief_approval_state"] == "not_approved"

        # Re-calling run-next when up to date returns 409 NO_PENDING_WORKFLOW_STEP cleanly
        idle_step = client.post(f"/api/projects/{pid}/workflow/run-next")
        assert idle_step.status_code == 409
        assert idle_step.json()["error"]["code"] == "NO_PENDING_WORKFLOW_STEP"

        # Calling explicit target without force_regenerate reuses cleanly
        reused = client.post(
            f"/api/projects/{pid}/workflow/run-next",
            json={"target_stage": "brief_generation", "force_regenerate": False},
        )
        assert reused.status_code == 200
        assert reused.json()["reused_existing"] is True

        # Edit brief manually, then edit source -> downstream stages become stale while edits stay
        bid = s4.json()["run_id"]
        patch_brf = client.patch(
            f"/api/projects/{pid}/briefs/{bid}",
            json={
                "expected_revision": 1,
                "overview": "Manual overview v1",
                "review_status": "reviewed",
            },
        )
        assert patch_brf.status_code == 200
        reviewed_wf = client.get(f"/api/projects/{pid}/workflow").json()
        assert reviewed_wf["brief_approval_state"] == "not_approved"
        rev_stage = next(s for s in reviewed_wf["stages"] if s["stage"] == "brief_review")
        assert rev_stage["status"] == "completed"

        # Modify first source -> triggers full downstream staleness without deleting brief v1
        s0 = proj["sources"][0]
        upd_src = client.patch(
            f"/api/projects/{pid}/sources/{s0['source_id']}",
            json={
                "expected_revision": 1,
                "content": s0["content"] + " Add express checkout details.",
            },
        )
        assert upd_src.status_code == 200
        stale_wf = client.get(f"/api/projects/{pid}/workflow").json()
        for stage_id in ("extraction", "analysis", "clarification_generation", "brief_generation"):
            assert next(s for s in stale_wf["stages"] if s["stage"] == stage_id)["is_stale"] is True

        # Cannot jump directly to brief while extraction is stale
        stale_jump = client.post(
            f"/api/projects/{pid}/workflow/run-next",
            json={"target_stage": "brief_generation"},
        )
        assert stale_jump.status_code == 409

        # Cross-user isolation on workflow endpoints (Bob cannot access Alice's project)
        client.app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(  # type: ignore[union-attr]
            user_id="bob", email="bob@example.com", access_token="bob-jwt"
        )
        assert client.get(f"/api/projects/{pid}/workflow").status_code == 404
        assert client.post(f"/api/projects/{pid}/workflow/run-next").status_code == 404
        client.app.dependency_overrides.pop(get_current_user, None)
    finally:
        client.app.dependency_overrides.pop(get_ai_provider_manager, None)


def test_api_provider_failure_and_safe_retry_preserves_upstream_data(
    client: TestClient,
) -> None:
    proj = client.post(
        "/api/projects",
        json={
            "title": "Provider Failure Recovery",
            "category": "software_development",
            "sources": [
                {
                    "source_type": "written_message",
                    "content": "Customers export reports as CSV. Timeline is ASAP.",
                }
            ],
        },
    ).json()
    pid = proj["project_id"]
    sid = proj["sources"][0]["source_id"]

    good_mgr = _make_mgr(
        [
            {
                "title": "CSV export",
                "description": "Export reports as CSV.",
                "extraction_category": "functional",
                "scope_type": "positive_requirement",
                "stated_actor": "client",
                "evidence": [{"source_id": sid, "quoted_text": "export reports as CSV"}],
                "is_potential_conflict": False,
                "conflict_note": None,
            }
        ]
    )
    bad_mgr = _make_mgr([], scenario="unavailable")
    client.app.dependency_overrides[get_ai_provider_manager] = lambda: good_mgr  # type: ignore[union-attr]
    try:
        # E1 succeeds
        r1 = client.post(f"/api/projects/{pid}/workflow/run-next")
        assert r1.status_code == 200
        ext_run_id = r1.json()["run_id"]

        # Swap to unavailable provider -> E2 fails with 503 cleanly
        client.app.dependency_overrides[get_ai_provider_manager] = lambda: bad_mgr  # type: ignore[union-attr]
        r2_fail = client.post(f"/api/projects/{pid}/workflow/run-next")
        assert r2_fail.status_code == 503

        wf_fail = client.get(f"/api/projects/{pid}/workflow").json()
        ext_fail = next(s for s in wf_fail["stages"] if s["stage"] == "extraction")
        assert ext_fail["current_run_id"] == ext_run_id
        amb_st = next(s for s in wf_fail["stages"] if s["stage"] == "analysis")
        assert amb_st["status"] == "failed"
        assert amb_st["ready"] is True
        assert amb_st["last_error_code"] == "PROVIDER_UNAVAILABLE"

        # Restore healthy provider -> retry analysis succeeds and preserves same E1 run
        client.app.dependency_overrides[get_ai_provider_manager] = lambda: good_mgr  # type: ignore[union-attr]
        r2_ok = client.post(
            f"/api/projects/{pid}/workflow/run-next",
            json={"target_stage": "analysis"},
        )
        assert r2_ok.status_code == 200
        wf_ok = r2_ok.json()["workflow"]
        assert next(s for s in wf_ok["stages"] if s["stage"] == "analysis")["status"] == "completed"
        ext_ok = next(s for s in wf_ok["stages"] if s["stage"] == "extraction")
        assert ext_ok["current_run_id"] == ext_run_id
    finally:
        client.app.dependency_overrides.pop(get_ai_provider_manager, None)


def test_workflow_quality_evaluation_harness() -> None:
    report = asyncio.run(evaluate_workflow_dataset())
    assert report.total_scenarios == 6
    assert report.passed_scenarios == 6
    assert report.failed_scenarios == 0
    assert report.workflow_completion_reliability == 1.0
    assert report.cross_engine_reference_correctness == 1.0
    assert report.stage_readiness_accuracy == 1.0
    assert report.stale_state_correctness == 1.0
    assert report.data_preservation == 1.0
    assert report.duplicate_operation_handling == 1.0
    assert report.error_recovery == 1.0
    assert report.approval_safeguard_violations == 0
    assert report.failure_categories == {}
