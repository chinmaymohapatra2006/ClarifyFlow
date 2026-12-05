"""Authenticated API, cross-user security, provider fallback, and staleness tests for Engine 1."""

import json

import httpx
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings
from app.db.dependencies import get_project_repository
from app.db.memory import InMemoryProjectRepository
from app.main import create_app
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.providers.dependencies import get_ai_provider_manager
from app.services.extraction_service import InMemoryExtractionRunStore, get_extraction_run_store


def _mock_manager_for(
    fixture_payload: dict | None = None, *, scenario: str = "success"
) -> AIProviderManager:
    fixtures = {"requirement_extraction": fixture_payload} if fixture_payload else {}
    mock = MockProvider(scenario=scenario, fixtures=fixtures)  # type: ignore[arg-type]
    return AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
        base_backoff_seconds=0.0,
    )


def test_extract_endpoint_happy_path_and_staleness_detection(client: TestClient) -> None:
    created = client.post(
        "/api/projects",
        json={
            "title": "Clothing Store",
            "category": "website_development",
            "sources": [
                {
                    "source_type": "written_message",
                    "content": "I need an online clothing store with online payments.",
                },
                {
                    "source_type": "phone_call_notes",
                    "content": "Client might add coupons later.",
                },
            ],
        },
    ).json()
    pid = created["project_id"]
    s1_id = created["sources"][0]["source_id"]
    s2_id = created["sources"][1]["source_id"]

    manager = _mock_manager_for(
        {
            "candidates": [
                {
                    "title": "Online clothing store",
                    "description": "Build an online clothing store.",
                    "extraction_category": "project_objective",
                    "scope_type": "positive_requirement",
                    "stated_actor": "developer",
                    "evidence": [{"source_id": s1_id, "quoted_text": "online clothing store"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
                {
                    "title": "Discount coupons (tentative)",
                    "description": "Client might add coupons later.",
                    "extraction_category": "tentative",
                    "scope_type": "tentative_idea",
                    "stated_actor": "client",
                    "evidence": [{"source_id": s2_id, "quoted_text": "might add coupons later"}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                },
            ],
            "warnings": [],
        }
    )
    client.app.dependency_overrides[get_ai_provider_manager] = lambda: manager  # type: ignore[attr-defined]

    extract_res = client.post(f"/api/projects/{pid}/extract")
    assert extract_res.status_code == 200
    body = extract_res.json()
    assert body["project_id"] == pid
    assert body["extraction_status"] == "completed"
    assert body["is_stale"] is False
    assert len(body["candidates"]) == 2
    assert body["candidates"][0]["review_status"] == "pending_review"
    assert body["candidates"][0]["approval_state"] == "not_approved"

    # Latest extraction matches initially
    latest_ok = client.get(f"/api/projects/{pid}/extract/latest")
    assert latest_ok.status_code == 200
    assert latest_ok.json()["is_stale"] is False

    # Editing source marks extraction stale
    patch_res = client.patch(
        f"/api/projects/{pid}/sources/{s2_id}",
        json={"content": "Updated: coupons are definitely excluded.", "expected_revision": 1},
    )
    assert patch_res.status_code == 200

    latest_stale = client.get(f"/api/projects/{pid}/extract/latest")
    assert latest_stale.status_code == 200
    assert latest_stale.json()["is_stale"] is True
    assert latest_stale.json()["extraction_status"] == "stale"


def test_extract_endpoint_rejects_empty_sources_and_handles_provider_outage(
    client: TestClient,
) -> None:
    empty_proj = client.post(
        "/api/projects",
        json={"title": "Empty", "category": "website_development"},
    ).json()
    pid = empty_proj["project_id"]

    res_empty = client.post(f"/api/projects/{pid}/extract")
    assert res_empty.status_code == 422
    assert res_empty.json()["error"]["code"] == "NO_SOURCES_TO_EXTRACT"

    # Add source and simulate provider unavailability -> 503 preserving sources
    client.post(
        f"/api/projects/{pid}/sources",
        json={"source_type": "written_message", "content": "Need booking portal."},
    )
    client.app.dependency_overrides[get_ai_provider_manager] = (  # type: ignore[attr-defined]
        lambda: _mock_manager_for(scenario="unavailable")
    )
    res_down = client.post(f"/api/projects/{pid}/extract")
    assert res_down.status_code == 503
    assert "preserved" in res_down.json()["error"]["message"].lower()

    # Original source remains intact
    sources = client.get(f"/api/projects/{pid}/sources").json()
    assert len(sources) == 1
    assert sources[0]["content"] == "Need booking portal."


def test_extract_endpoint_enforces_auth_and_cross_user_isolation() -> None:
    shared_repo = InMemoryProjectRepository()
    shared_store = InMemoryExtractionRunStore()
    settings = Settings(
        environment="test",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_test",
    )

    # Unauthenticated request rejected with 401
    unauth_app = create_app(settings)
    unauth_client = TestClient(unauth_app, raise_server_exceptions=False)
    assert unauth_client.post("/api/projects/proj_1/extract").status_code == 401

    app = create_app(settings)
    app.dependency_overrides[get_project_repository] = lambda: shared_repo
    app.dependency_overrides[get_extraction_run_store] = lambda: shared_store
    identity = {"user_id": "user-a"}
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=identity["user_id"],
        access_token="tok",
    )

    test_client = TestClient(app, raise_server_exceptions=False)
    proj_a = test_client.post(
        "/api/projects",
        json={
            "title": "User A Private",
            "category": "website_development",
            "sources": [{"source_type": "written_message", "content": "Private scope"}],
        },
    ).json()
    pid_a = proj_a["project_id"]

    # Switch to User B -> cannot trigger extraction or read User A's latest extraction
    identity["user_id"] = "user-b"
    assert test_client.post(f"/api/projects/{pid_a}/extract").status_code == 404
    assert test_client.get(f"/api/projects/{pid_a}/extract/latest").status_code == 404


def test_engine1_gemini_to_groq_fallback_via_mocked_http_transport() -> None:
    from datetime import UTC, datetime

    from app.engines.extraction import ExtractionInput, RequirementExtractionEngine
    from app.providers import GeminiProvider, GroqProvider
    from app.schemas import SourceRecord, SourceType

    src = SourceRecord(
        source_id="SRC-HTTP-1",
        project_id="PROJ-HTTP",
        source_type=SourceType.WRITTEN_MESSAGE,
        content="I need an Android app for field inspections.",
        entered_by="freelancer",
        created_at=datetime.now(UTC),
    )

    gemini_down = GeminiProvider(
        api_key="g-key",
        transport=httpx.MockTransport(lambda req: httpx.Response(503, json={})),
    )
    groq_ok = GroqProvider(
        api_key="q-key",
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "content": json.dumps(
                                    {
                                        "candidates": [
                                            {
                                                "title": "Android field inspection app",
                                                "description": "Android app for field inspections.",
                                                "extraction_category": "platform",
                                                "scope_type": "positive_requirement",
                                                "stated_actor": "developer",
                                                "evidence": [
                                                    {
                                                        "source_id": "SRC-HTTP-1",
                                                        "quoted_text": (
                                                            "Android app for field inspections"
                                                        ),
                                                    }
                                                ],
                                                "is_potential_conflict": False,
                                                "conflict_note": None,
                                            }
                                        ],
                                        "warnings": [],
                                    }
                                )
                            },
                        }
                    ],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 25, "total_tokens": 75},
                },
            )
        ),
    )

    manager = AIProviderManager(
        providers={AIProviderKind.GEMINI: gemini_down, AIProviderKind.GROQ: groq_ok},
        primary_provider=AIProviderKind.GEMINI,
        fallback_provider=AIProviderKind.GROQ,
        enable_fallback=True,
        max_retries=1,
        base_backoff_seconds=0.0,
    )
    engine = RequirementExtractionEngine(manager)

    import asyncio

    out = asyncio.run(
        engine.run(
            ExtractionInput(
                project_id="PROJ-HTTP",
                project_category="mobile_app_development",
                sources=[src],
            )
        )
    )
    assert out.provider == AIProviderKind.GROQ
    assert out.fallback_used is True
    assert out.candidates[0].title == "Android field inspection app"


def test_concurrent_duplicate_extraction_coalesces_and_preserves_sequential_reruns() -> None:
    import asyncio
    from datetime import UTC, datetime

    from app.engines.extraction import ExtractionOutput
    from app.providers.base import AIProviderKind
    from app.schemas import Project, SourceRecord, SourceType
    from app.services.extraction_service import ExtractionService, InMemoryExtractionRunStore

    async def verify() -> None:
        repo = InMemoryProjectRepository()
        store = InMemoryExtractionRunStore()
        proj = Project(
            project_id="proj_conc",
            owner_id="user-1",
            title="Concurrent Test",
            description="",
            category="website_development",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            sources=[
                SourceRecord(
                    source_id="src_1",
                    project_id="proj_conc",
                    source_type=SourceType.WRITTEN_MESSAGE,
                    content="I need an online clothing store.",
                    entered_by="freelancer",
                    created_at=datetime.now(UTC),
                )
            ],
        )
        await repo.create_project(proj)

        service = ExtractionService(
            repository=repo,
            provider_manager=_mock_manager_for(),
            run_store=store,
        )
        call_count = 0

        async def fake_run(payload):
            nonlocal call_count
            call_count += 1
            await asyncio.sleep(0.05)
            return ExtractionOutput(
                project_id=payload.project_id,
                run_id=f"ext_{call_count}",
                source_fingerprint="fp_1",
                source_revisions={"src_1": 1},
                analyzed_source_count=1,
                provider=AIProviderKind.MOCK,
                model="mock-v1",
                prompt_version="extract-v2",
                candidates=[],
                created_at=datetime.now(UTC),
            )

        service._engine.run = fake_run  # type: ignore[method-assign]

        r1, r2 = await asyncio.gather(
            service.extract_for_project("proj_conc", owner_id="user-1"),
            service.extract_for_project("proj_conc", owner_id="user-1"),
        )
        assert call_count == 1
        assert {r1.reused_in_flight, r2.reused_in_flight} == {False, True}
        assert r1.run_id == r2.run_id

        # Subsequent explicit re-run is allowed and gets a new run_id
        r3 = await service.extract_for_project("proj_conc", owner_id="user-1")
        assert call_count == 2
        assert r3.reused_in_flight is False
        assert r3.run_id != r1.run_id
        assert len(await store.get_run_history("user-1", "proj_conc")) == 2

    asyncio.run(verify())


def test_mid_flight_source_edit_marks_extraction_run_stale() -> None:
    import asyncio
    from datetime import UTC, datetime

    from app.engines.extraction import ExtractionOutput
    from app.providers.base import AIProviderKind
    from app.schemas import Project, SourceRecord, SourceType
    from app.services.extraction_service import ExtractionService, InMemoryExtractionRunStore

    async def verify() -> None:
        repo = InMemoryProjectRepository()
        store = InMemoryExtractionRunStore()
        proj = Project(
            project_id="proj_race",
            owner_id="user-1",
            title="Race Test",
            description="",
            category="website_development",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            revision=1,
            sources=[
                SourceRecord(
                    source_id="src_1",
                    project_id="proj_race",
                    source_type=SourceType.WRITTEN_MESSAGE,
                    content="Need 5 pages.",
                    entered_by="freelancer",
                    revision=1,
                    created_at=datetime.now(UTC),
                )
            ],
        )
        await repo.create_project(proj)

        service = ExtractionService(
            repository=repo,
            provider_manager=_mock_manager_for(),
            run_store=store,
        )

        async def edit_mid_flight(payload):
            current = await repo.get_project("proj_race", owner_id="user-1")
            assert current is not None
            edited_source = current.sources[0].model_copy(
                update={"content": "Need 6 pages now.", "revision": 2}
            )
            await repo.update_project(
                current.model_copy(
                    update={"sources": [edited_source], "revision": 2, "analysis_stale": True}
                ),
                owner_id="user-1",
            )
            return ExtractionOutput(
                project_id=payload.project_id,
                run_id="ext_stale_race",
                source_fingerprint="old_fp",
                source_revisions={"src_1": 1},
                analyzed_source_count=1,
                provider=AIProviderKind.MOCK,
                model="mock-v1",
                prompt_version="extract-v2",
                candidates=[],
                created_at=datetime.now(UTC),
            )

        service._engine.run = edit_mid_flight  # type: ignore[method-assign]
        res = await service.extract_for_project("proj_race", owner_id="user-1")
        assert res.is_stale is True
        assert res.extraction_status == "stale"
        assert any("modified while extraction was running" in w.lower() for w in res.warnings)

    asyncio.run(verify())


def test_section_31_3_source_clothing_acceptance_api_flow(client: TestClient) -> None:
    created = client.post(
        "/api/projects",
        json={
            "title": "Clothing E-commerce Website",
            "category": "website_development",
            "sources": [
                {
                    "source_type": "written_message",
                    "content": (
                        "I want a modern clothing website with product listings, search "
                        "functionality, and online payments. It should work well on mobile "
                        "devices. I will provide product photos. We do not need a customer "
                        "loyalty program."
                    ),
                },
                {
                    "source_type": "phone_call_notes",
                    "content": (
                        "The client mentioned wanting five main pages. They have not selected "
                        "a payment gateway. Discount coupons might be added later. They said "
                        "the site should be completed ASAP."
                    ),
                },
                {
                    "source_type": "email",
                    "content": (
                        "We now expect six main pages instead of five. Please keep the "
                        "contact form in the initial scope."
                    ),
                },
            ],
        },
    ).json()
    pid = created["project_id"]
    s1, s2, s3 = [s["source_id"] for s in created["sources"]]

    from fixtures.extraction_dataset import build_extraction_evaluation_dataset

    case30 = next(c for c in build_extraction_evaluation_dataset() if c.case_id == "CASE-30")
    id_map = {"SRC-01": s1, "SRC-02": s2, "SRC-03": s3}
    mapped_cands = []
    for cand in case30.mock_candidates:
        mapped = {
            **cand,
            "evidence": [
                {"source_id": id_map[ev["source_id"]], "quoted_text": ev["quoted_text"]}
                for ev in cand["evidence"]
            ],
        }
        mapped_cands.append(mapped)

    client.app.dependency_overrides[get_ai_provider_manager] = (  # type: ignore[attr-defined]
        lambda: _mock_manager_for({"candidates": mapped_cands, "warnings": []})
    )

    res = client.post(f"/api/projects/{pid}/extract")
    assert res.status_code == 200
    body = res.json()
    assert len(body["candidates"]) == 13
    assert body["analyzed_source_count"] == 3
    assert body["source_revisions"] == {s1: 1, s2: 1, s3: 1}

    conflicts = [c for c in body["candidates"] if c["is_potential_conflict"]]
    assert len(conflicts) == 2
    assert conflicts[1]["candidate_id"] in conflicts[0]["related_candidate_ids"]
    exclusions = [c for c in body["candidates"] if c["scope_type"] == "explicit_exclusion"]
    assert len(exclusions) == 1
    tentatives = [c for c in body["candidates"] if c["scope_type"] == "tentative_idea"]
    assert len(tentatives) == 2
    assert all(c["review_status"] == "pending_review" for c in body["candidates"])
    assert all(c["approval_state"] == "not_approved" for c in body["candidates"])

    # Invalid JSON / timeout / oversized errors preserve project sources
    client.app.dependency_overrides[get_ai_provider_manager] = (  # type: ignore[attr-defined]
        lambda: _mock_manager_for(scenario="invalid_json")
    )
    assert client.post(f"/api/projects/{pid}/extract").status_code == 422
    client.app.dependency_overrides[get_ai_provider_manager] = (  # type: ignore[attr-defined]
        lambda: _mock_manager_for(scenario="timeout")
    )
    assert client.post(f"/api/projects/{pid}/extract").status_code == 503
    assert len(client.get(f"/api/projects/{pid}/sources").json()) == 3
