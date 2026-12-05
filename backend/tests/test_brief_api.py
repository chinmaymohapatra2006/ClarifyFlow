"""API, Supabase persistence, & Section 42-43 E2E tests for Engine 4 Project Briefs."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedUser, get_current_user
from app.db.brief_store import SupabaseBriefStore
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.providers.dependencies import get_ai_provider_manager
from app.schemas.brief import ProjectBrief
from app.schemas.enums import ApprovalState


def _mock_pipeline_manager(
    *,
    extraction_payload: dict[str, Any],
    ambiguity_payload: dict[str, Any],
    clarification_payload: dict[str, Any],
    wording_payload: dict[str, Any] | None = None,
) -> AIProviderManager:
    fixtures: dict[str, object] = {
        "requirement_extraction": extraction_payload,
        "ambiguity_detection": ambiguity_payload,
        "clarification_generation": clarification_payload,
    }
    if wording_payload is not None:
        fixtures["brief_wording_polish"] = wording_payload
    mock = MockProvider(fixtures=fixtures)
    return AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
        base_backoff_seconds=0.0,
    )


def _seed_clothing_store_pipeline(client: TestClient) -> tuple[str, list[str]]:
    """Seed Section 42 Clothing E-commerce Website across intake + Engines 1, 2, & 3."""
    res = client.post(
        "/api/projects",
        json={
            "title": "Clothing E-commerce Website",
            "description": "Online clothing storefront.",
            "category": "website_development",
            "sources": [
                {
                    "source_type": "written_message",
                    "title": "Client Request",
                    "content": (
                        "I want an online clothing store where customers can browse products, "
                        "search for clothing, and make online payments. The website must work "
                        "on mobile devices. I will provide the product photographs. We do not "
                        "need a loyalty program."
                    ),
                    "entered_by": "client",
                    "client_confirmation": "client_stated",
                    "evidence_origin": "client_direct",
                },
                {
                    "source_type": "phone_call_notes",
                    "title": "Call Notes",
                    "content": (
                        "The client mentioned five main pages. The payment gateway has not "
                        "been selected. Discount coupons might be added later. The website "
                        "should be completed ASAP."
                    ),
                    "entered_by": "freelancer",
                    "client_confirmation": "unverified",
                    "evidence_origin": "freelancer_meeting_notes",
                },
                {
                    "source_type": "email",
                    "title": "Follow-up Email",
                    "content": (
                        "We now expect six pages instead of five. Include a contact form "
                        "in the initial scope."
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

    mgr = _mock_pipeline_manager(
        extraction_payload={
            "candidates": [
                {
                    "title": "Product browsing and search",
                    "description": "Customers can browse and search clothing items.",
                    "extraction_category": "functional",
                    "scope_type": "positive_requirement",
                    "stated_actor": "client",
                    "evidence": [
                        {"source_id": sids[0], "quoted_text": "customers can browse products"}
                    ],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Online payments",
                    "description": "Support online payments.",
                    "extraction_category": "functional",
                    "scope_type": "positive_requirement",
                    "stated_actor": "client",
                    "evidence": [
                        {"source_id": sids[0], "quoted_text": "make online payments"}
                    ],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Mobile compatibility",
                    "description": "The website must work on mobile devices.",
                    "extraction_category": "non_functional",
                    "scope_type": "positive_requirement",
                    "stated_actor": "client",
                    "evidence": [
                        {"source_id": sids[0], "quoted_text": "work on mobile devices"}
                    ],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Client product photographs",
                    "description": "Client will provide the product photographs.",
                    "extraction_category": "responsibility",
                    "scope_type": "positive_requirement",
                    "stated_actor": "client",
                    "evidence": [
                        {
                            "source_id": sids[0],
                            "quoted_text": "I will provide the product photographs",
                        }
                    ],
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
                        {
                            "source_id": sids[0],
                            "quoted_text": "We do not need a loyalty program",
                        }
                    ],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Five main pages",
                    "description": "Phone notes say five main pages.",
                    "extraction_category": "deliverable",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sids[1], "quoted_text": "five main pages"}],
                    "is_potential_conflict": True,
                    "conflict_note": "Five vs six pages",
                },
                {
                    "title": "Discount coupons tentative",
                    "description": "Discount coupons might be added later.",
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
                    "title": "ASAP deadline",
                    "description": "Completed ASAP.",
                    "extraction_category": "timeline",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": sids[1], "quoted_text": "completed ASAP"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Six pages follow-up",
                    "description": "Follow-up expects six pages.",
                    "extraction_category": "deliverable",
                    "scope_type": "positive_requirement",
                    "stated_actor": "client",
                    "evidence": [
                        {"source_id": sids[2], "quoted_text": "six pages instead of five"}
                    ],
                    "is_potential_conflict": True,
                    "conflict_note": "Five vs six pages",
                },
                {
                    "title": "Contact form",
                    "description": "Include a contact form.",
                    "extraction_category": "functional",
                    "scope_type": "positive_requirement",
                    "stated_actor": "client",
                    "evidence": [{"source_id": sids[2], "quoted_text": "Include a contact form"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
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
    assert client.post(f"/api/projects/{pid}/extract").status_code == 200
    assert client.post(f"/api/projects/{pid}/analyze-ambiguity").status_code == 200
    assert client.post(f"/api/projects/{pid}/clarifications/generate").status_code == 200
    return pid, sids


def test_section42_43_clothing_store_brief_editing_staleness_and_regeneration(
    client: TestClient,
) -> None:
    pid, _sids = _seed_clothing_store_pipeline(client)

    # Record developer_proposes on payment gateway while leaving deadline unanswered
    clar_res = client.get(f"/api/projects/{pid}/clarifications")
    assert clar_res.status_code == 200
    questions = clar_res.json()["questions"]
    q_pay = next(q for q in questions if "payment gateway" in q["question_text"].lower())
    assert (
        client.post(
            f"/api/projects/{pid}/clarifications/{q_pay['question_id']}/responses",
            json={
                "decision_option": "developer_proposes",
                "response_text": "Developer to recommend gateway.",
            },
        ).status_code
        == 201
    )

    # Generate Project Brief EVEN THOUGH deadline & page scope are unanswered
    gen_res = client.post(f"/api/projects/{pid}/briefs/generate")
    assert gen_res.status_code == 200
    brief = gen_res.json()
    assert brief["version"] == 1
    assert brief["revision"] == 1
    assert brief["approval_state"] == "not_approved"

    # Confirmed-only deliverable rule: no client_approved scope yet -> approved list empty!
    assert brief["confirmed_deliverables"] == []
    assert len(brief["preliminary_deliverables"]) >= 2

    # Separate sections verified
    excl_titles = {e["title"] for e in brief["explicit_exclusions"]}
    assert "No loyalty program" in excl_titles
    tent_titles = {t["title"] for t in brief["tentative_future_scope"]}
    assert "Discount coupons tentative" in tent_titles
    assert len(brief["client_responsibilities"]) >= 1
    assert all(
        "photograph" not in d["title"].lower()
        for d in [*brief["confirmed_deliverables"], *brief["preliminary_deliverables"]]
    )
    assert "to be confirmed" in brief["timeline"].lower()
    assert len(brief["unresolved_decisions"]) >= 2

    # Must NEVER invent features, gateways, or stack
    serialized = gen_res.text.lower()
    for forbidden in (
        "stripe",
        "razorpay",
        "customer registration",
        "order tracking",
        "inventory dashboard",
    ):
        assert forbidden not in serialized

    # Edit permitted fields & verify protected fields remain untouched
    bid = brief["brief_id"]
    orig_prelim_count = len(brief["preliminary_deliverables"])
    orig_excl = brief["explicit_exclusions"]
    patch_res = client.patch(
        f"/api/projects/{pid}/briefs/{bid}",
        json={
            "expected_revision": 1,
            "overview": "Updated internal overview for Clothing E-commerce Website.",
            "target_users": "Online apparel shoppers.",
            "section_notes": {"project_overview": "Preserve this manual note"},
            "review_status": "reviewed",
        },
    )
    assert patch_res.status_code == 200
    edited = patch_res.json()
    assert edited["revision"] == 2
    assert edited["overview"] == "Updated internal overview for Clothing E-commerce Website."
    assert edited["approval_state"] == "not_approved"
    assert len(edited["preliminary_deliverables"]) == orig_prelim_count
    assert edited["explicit_exclusions"] == orig_excl

    # Reload persisted draft
    reloaded = client.get(f"/api/projects/{pid}/briefs/{bid}")
    assert reloaded.status_code == 200
    assert (
        reloaded.json()["overview"]
        == "Updated internal overview for Clothing E-commerce Website."
    )

    # Stale revision -> 409 REVISION_CONFLICT
    conflict_patch = client.patch(
        f"/api/projects/{pid}/briefs/{bid}",
        json={"expected_revision": 1, "overview": "Stale attempt"},
    )
    assert conflict_patch.status_code == 409
    assert conflict_patch.json()["error"]["code"] == "REVISION_CONFLICT"

    # Protected field tamper -> 422
    tamper_patch = client.patch(
        f"/api/projects/{pid}/briefs/{bid}",
        json={"expected_revision": 2, "approval_state": "approved"},
    )
    assert tamper_patch.status_code == 422

    # Mutate upstream source -> brief marked stale, PATCH blocked (409 STALE_BRIEF),
    # regenerate creates v2 preserving manual section notes & v1 history
    src_add = client.post(
        f"/api/projects/{pid}/sources",
        json={
            "source_type": "email",
            "title": "Late size filter email",
            "content": "Also include size filters.",
            "entered_by": "client",
        },
    )
    assert src_add.status_code == 201
    list_stale = client.get(f"/api/projects/{pid}/briefs")
    assert list_stale.status_code == 200
    assert list_stale.json()["is_stale"] is True

    stale_patch = client.patch(
        f"/api/projects/{pid}/briefs/{bid}",
        json={"expected_revision": 2, "overview": "Should fail while stale"},
    )
    assert stale_patch.status_code == 409
    assert stale_patch.json()["error"]["code"] == "STALE_BRIEF"

    # Attempting brief generation before refreshing stale extraction -> 409 STALE_EXTRACTION_INPUT
    stale_gen = client.post(f"/api/projects/{pid}/briefs/generate")
    assert stale_gen.status_code == 409
    assert stale_gen.json()["error"]["code"] == "STALE_EXTRACTION_INPUT"

    # Refresh E1 + E2 -> generate v2 while preserving manual notes & v1 snapshot
    assert client.post(f"/api/projects/{pid}/extract").status_code == 200
    assert client.post(f"/api/projects/{pid}/analyze-ambiguity").status_code == 200
    v2_res = client.post(f"/api/projects/{pid}/briefs/generate")
    assert v2_res.status_code == 200
    v2 = v2_res.json()
    assert v2["version"] == 2
    assert v2["parent_brief_id"] == bid
    assert v2["section_notes"].get("project_overview") == "Preserve this manual note"
    assert any(h["version"] == 1 and h["event_type"] == "edited" for h in v2["revision_history"])
    assert any("overview" in n.lower() for n in v2["regeneration_notices"])

    # Prior version (v1) retains its manual overview intact
    v1_preserved = client.get(f"/api/projects/{pid}/briefs/{bid}")
    assert v1_preserved.status_code == 200
    assert (
        v1_preserved.json()["overview"]
        == "Updated internal overview for Clothing E-commerce Website."
    )

    # Quality report endpoint returns structurally valid summary + traceable links
    q_res = client.get(f"/api/projects/{pid}/briefs/{v2['brief_id']}/quality")
    assert q_res.status_code == 200
    q_body = q_res.json()
    assert q_body["is_structurally_valid"] is True
    assert q_body["summary"]["blocking_count"] == 0
    assert q_body["summary"]["approved_deliverables_count"] == 0

    # Compare endpoint contrasts v1 vs v2 and flags affected manual edits
    cmp_res = client.get(
        f"/api/projects/{pid}/briefs/compare",
        params={"base_version": 1, "target_version": 2},
    )
    assert cmp_res.status_code == 200
    cmp_body = cmp_res.json()
    assert cmp_body["old_version"] == 1
    assert cmp_body["new_version"] == 2
    assert "overview" in cmp_body["affected_manual_edits"]
    assert "overview" in cmp_body["changed_sections"]
    assert len(cmp_body["section_diffs"]) >= 2


def test_brief_compare_and_quality_error_guards(client: TestClient) -> None:
    pid, _sids = _seed_clothing_store_pipeline(client)
    gen = client.post(f"/api/projects/{pid}/briefs/generate")
    assert gen.status_code == 200
    bid = gen.json()["brief_id"]

    # Comparing with only 1 saved version returns 422
    cmp_err = client.get(f"/api/projects/{pid}/briefs/compare")
    assert cmp_err.status_code == 422
    assert cmp_err.json()["error"]["code"] == "INSUFFICIENT_BRIEF_VERSIONS"

    # Nonexistent brief quality -> 404
    q_err = client.get(f"/api/projects/{pid}/briefs/BRF-MISSING/quality")
    assert q_err.status_code == 404
    assert q_err.json()["error"]["code"] == "BRIEF_NOT_FOUND"

    # Cross-user isolation enforced on quality & compare
    client.app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(  # type: ignore[union-attr]
        user_id="bob", email="bob@example.com", access_token="bob-jwt"
    )
    assert client.get(f"/api/projects/{pid}/briefs/{bid}/quality").status_code == 404
    assert client.get(f"/api/projects/{pid}/briefs/compare").status_code == 404
    client.app.dependency_overrides.pop(get_current_user, None)


def test_cross_user_isolation_and_missing_analysis_guards(client: TestClient) -> None:
    p_empty = client.post(
        "/api/projects",
        json={"title": "Empty", "description": "No sources yet", "category": "other"},
    ).json()["project_id"]
    assert (
        client.post(f"/api/projects/{p_empty}/briefs/generate").json()["error"]["code"]
        == "SOURCES_REQUIRED"
    )

    p_no_ext = client.post(
        "/api/projects",
        json={
            "title": "Source Only",
            "description": "Has source",
            "category": "website_development",
            "sources": [{"source_type": "written_message", "content": "Build website."}],
        },
    ).json()["project_id"]
    assert client.post(f"/api/projects/{p_no_ext}/briefs/generate").status_code == 422

    # Bob cannot access Alice's briefs
    client.app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(  # type: ignore[union-attr]
        user_id="bob", email="bob@example.com", access_token="bob-jwt"
    )
    assert client.get(f"/api/projects/{p_no_ext}/briefs").status_code == 404
    assert client.post(f"/api/projects/{p_no_ext}/briefs/generate").status_code == 404
    client.app.dependency_overrides.pop(get_current_user, None)


def test_supabase_brief_store_enforces_jwt_rls_and_revision_locks() -> None:
    calls: list[tuple[str, str]] = []
    now = datetime.now(UTC)

    sample = ProjectBrief(
        brief_id="brf_supa_1",
        project_id="proj_s",
        title="Supabase Brief",
        overview="Draft overview.",
        approval_state=ApprovalState.NOT_APPROVED,
        source_fingerprint="fp_1",
        generated_at=now,
        updated_at=now,
    )

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path))
        assert req.headers["Authorization"] == "Bearer supa-jwt"
        if req.method == "POST":
            return httpx.Response(201, json=[])
        if req.method == "GET" and req.url.path.endswith("/project_briefs"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "brf_supa_1",
                        "project_id": "proj_s",
                        "version": 1,
                        "revision": 1,
                        "title": "Supabase Brief",
                        "source_fingerprint": "fp_1",
                        "is_stale": False,
                        "status": "draft_pending_review",
                        "review_status": "pending_review",
                        "approval_state": "not_approved",
                        "brief_payload": sample.model_dump(mode="json"),
                        "generated_at": now.isoformat(),
                        "updated_at": now.isoformat(),
                    }
                ],
            )
        if req.method == "PATCH":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "brf_supa_1",
                        "project_id": "proj_s",
                        "version": 1,
                        "revision": 2,
                        "title": "Supabase Brief",
                        "source_fingerprint": "fp_1",
                        "is_stale": False,
                        "status": "draft_pending_review",
                        "review_status": "pending_review",
                        "approval_state": "not_approved",
                        "brief_payload": {
                            **sample.model_dump(mode="json"),
                            "revision": 2,
                            "overview": "Updated draft overview.",
                        },
                        "generated_at": now.isoformat(),
                        "updated_at": now.isoformat(),
                    }
                ],
            )
        return httpx.Response(200, json=[])

    store = SupabaseBriefStore(
        supabase_url="https://demo.supabase.co",
        publishable_key="sb_pub",
        access_token="supa-jwt",
        transport=httpx.MockTransport(handler),
    )

    async def verify_supa() -> None:
        saved = await store.save_brief("alice", sample)
        assert saved.brief_id == "brf_supa_1"
        listed = await store.list_briefs("alice", "proj_s")
        assert len(listed) == 1
        assert listed[0].storage_mode == "supabase"
        updated = await store.update_brief(
            owner_id="alice",
            project_id="proj_s",
            brief=sample.model_copy(update={"revision": 2, "overview": "Updated draft overview."}),
            expected_revision=1,
        )
        assert updated.revision == 2

    asyncio.run(verify_supa())
    assert ("POST", "/rest/v1/project_briefs") in calls
    assert ("GET", "/rest/v1/project_briefs") in calls
    assert ("PATCH", "/rest/v1/project_briefs") in calls
