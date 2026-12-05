"""Comprehensive API tests for Project CRUD, Source management, and Intake completion."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.base import ProjectRepository, RepositoryError
from app.db.dependencies import get_project_repository
from app.main import create_app


def test_create_project_with_initial_sources_and_retrieve(client: TestClient) -> None:
    payload = {
        "title": "Clothing E-commerce Website",
        "description": "Client wants an online clothing store.",
        "category": "website_development",
        "sources": [
            {
                "source_type": "written_message",
                "content": "I need an online clothing website.\nMaybe add a blog later.",
                "entered_by": "freelancer",
                "client_confirmation": "unverified",
            },
            {
                "source_type": "phone_call_notes",
                "title": "Intro Call",
                "content": "The client said they will provide product photographs.",
                "entered_by": "freelancer",
            },
        ],
    }

    res = client.post("/api/projects", json=payload)
    assert res.status_code == 201
    data = res.json()

    assert data["project_id"].startswith("proj_")
    assert data["title"] == "Clothing E-commerce Website"
    assert data["workflow_status"] == "input_added"
    assert len(data["sources"]) == 2
    assert data["sources"][0]["source_id"] != data["sources"][1]["source_id"]
    expected_text = "I need an online clothing website.\nMaybe add a blog later."
    assert data["sources"][0]["content"] == expected_text
    assert data["sources"][1]["evidence_origin"] == "freelancer_meeting_notes"
    assert data["sources"][1]["client_confirmation"] == "unverified"

    fetched = client.get(f"/api/projects/{data['project_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["project_id"] == data["project_id"]


def test_atomic_batch_creation_rejects_invalid_source_without_partial_project(
    client: TestClient,
) -> None:
    res = client.post(
        "/api/projects",
        json={
            "title": "Broken Batch",
            "category": "website_development",
            "sources": [
                {"source_type": "written_message", "content": "Valid first source"},
                {
                    "source_type": "phone_call_notes",
                    "content": "Call notes",
                    "evidence_origin": "client_direct",
                },
            ],
        },
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "INVALID_SOURCE_PROVENANCE"

    listing = client.get("/api/projects")
    assert listing.status_code == 200
    assert listing.json()["total"] == 0


def test_project_validation_and_404_behavior(client: TestClient) -> None:
    empty_title = client.post(
        "/api/projects",
        json={"title": "   ", "category": "website_development"},
    )
    assert empty_title.status_code == 422
    assert empty_title.json()["error"]["code"] == "validation_error"

    bad_cat = client.post(
        "/api/projects",
        json={"title": "Valid Title", "category": "crypto_nft"},
    )
    assert bad_cat.status_code == 422
    assert bad_cat.json()["error"]["code"] == "INVALID_CATEGORY"

    missing = client.get("/api/projects/proj_does_not_exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "PROJECT_NOT_FOUND"


def test_list_projects_empty_and_disabled_in_production(client: TestClient) -> None:
    empty_res = client.get("/api/projects")
    assert empty_res.status_code == 200
    assert empty_res.json()["items"] == []
    assert empty_res.json()["total"] == 0

    prod_settings = Settings.model_construct(
        app_name="clarifyflow-backend",
        app_version="0.1.0",
        environment="production",
        log_level="INFO",
        cors_origins=["http://localhost:5173"],
        storage_backend="memory",
        supabase_timeout_seconds=10.0,
    )
    prod_app = create_app(prod_settings)
    prod_client = TestClient(prod_app, raise_server_exceptions=False)
    blocked = prod_client.get("/api/projects")
    assert blocked.status_code == 401
    assert blocked.json()["error"]["code"] == "UNAUTHORIZED"


def test_update_project_preserves_id_and_sources(client: TestClient) -> None:
    created = client.post(
        "/api/projects",
        json={
            "title": "Initial Title",
            "description": "Old desc",
            "category": "website_development",
            "sources": [{"source_type": "email", "content": "Original email text"}],
        },
    ).json()

    pid = created["project_id"]
    updated = client.patch(
        f"/api/projects/{pid}",
        json={
            "title": "Updated Title",
            "description": "New desc",
            "category": "software_development",
        },
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["project_id"] == pid
    assert body["title"] == "Updated Title"
    assert body["description"] == "New desc"
    assert body["category"] == "software_development"
    assert len(body["sources"]) == 1
    assert body["sources"][0]["content"] == "Original email text"


def test_source_crud_across_all_channels_and_cross_project_isolation(client: TestClient) -> None:
    proj_a = client.post(
        "/api/projects",
        json={"title": "Project A", "category": "website_development"},
    ).json()
    proj_b = client.post(
        "/api/projects",
        json={"title": "Project B", "category": "mobile_app_development"},
    ).json()

    pid_a = proj_a["project_id"]
    pid_b = proj_b["project_id"]

    # Add written, phone, virtual, and in-person sources
    s1 = client.post(
        f"/api/projects/{pid_a}/sources",
        json={"source_type": "written_message", "content": "Need product catalog."},
    )
    s2 = client.post(
        f"/api/projects/{pid_a}/sources",
        json={
            "source_type": "phone_call_notes",
            "title": "Call 1",
            "content": "Payment gateway undecided.",
            "source_date": "2026-12-05T00:00:00Z",
        },
    )
    s3 = client.post(
        f"/api/projects/{pid_a}/sources",
        json={"source_type": "virtual_meeting_notes", "content": "Reviewed mobile layout."},
    )
    s4 = client.post(
        f"/api/projects/{pid_a}/sources",
        json={"source_type": "in_person_meeting_notes", "content": "Discussed delivery timeline."},
    )
    assert all(r.status_code == 201 for r in (s1, s2, s3, s4))

    s2_id = s2.json()["source_id"]
    s1_id = s1.json()["source_id"]

    # Edit s2 and verify s1 untouched + revision incremented
    patched = client.patch(
        f"/api/projects/{pid_a}/sources/{s2_id}",
        json={
            "content": "Payment gateway still undecided after follow-up.",
            "expected_revision": 1,
        },
    )
    assert patched.status_code == 200
    assert patched.json()["revision"] == 2
    assert patched.json()["evidence_origin"] == "freelancer_meeting_notes"

    # Stale revision rejected with 409
    stale = client.patch(
        f"/api/projects/{pid_a}/sources/{s2_id}",
        json={"content": "Stale edit", "expected_revision": 1},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "SOURCE_REVISION_CONFLICT"

    # Cross-project source update rejected with 404
    cross = client.patch(
        f"/api/projects/{pid_b}/sources/{s2_id}",
        json={"content": "Cross-project hijack attempt"},
    )
    assert cross.status_code == 404

    sources_a = client.get(f"/api/projects/{pid_a}/sources").json()
    assert len(sources_a) == 4
    src_a_1 = next(s for s in sources_a if s["source_id"] == s1_id)
    assert src_a_1["content"] == "Need product catalog."


def test_intake_completion_and_revalidation_after_source_deletion(client: TestClient) -> None:
    proj = client.post(
        "/api/projects",
        json={"title": "Intake Test", "category": "website_development"},
    ).json()
    pid = proj["project_id"]

    # Completing intake with 0 sources fails with 422
    incomplete = client.post(f"/api/projects/{pid}/intake/complete")
    assert incomplete.status_code == 422
    assert incomplete.json()["error"]["code"] == "INTAKE_INCOMPLETE"

    # Add a source and complete intake
    src = client.post(
        f"/api/projects/{pid}/sources",
        json={"source_type": "written_message", "content": "Build a 5-page site."},
    ).json()

    completed = client.post(f"/api/projects/{pid}/intake/complete")
    assert completed.status_code == 200
    assert completed.json()["workflow_status"] == "ready_for_analysis"
    assert completed.json()["project"]["requirements"] == []
    assert completed.json()["project"]["brief"] is None

    # Deleting the only source reverts workflow_status to new_project
    del_res = client.delete(f"/api/projects/{pid}/sources/{src['source_id']}")
    assert del_res.status_code == 204
    after_del = client.get(f"/api/projects/{pid}").json()
    assert after_del["workflow_status"] == "new_project"

    # Deleting project cleans up completely
    del_proj = client.delete(f"/api/projects/{pid}")
    assert del_proj.status_code == 204
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_error_handling_for_invalid_json_oversized_content_and_repo_failure(
    client: TestClient,
) -> None:
    bad_json = client.post(
        "/api/projects",
        content="{not-valid-json",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 422
    assert bad_json.json()["error"]["code"] == "validation_error"

    oversized = client.post(
        "/api/projects",
        json={
            "title": "Oversized Test",
            "category": "website_development",
            "sources": [{"source_type": "written_message", "content": "a" * 15001}],
        },
    )
    assert oversized.status_code == 422

    # Simulate unexpected repository failure without leaking raw exception trace
    class FailingRepo:
        async def get_project(
            self, project_id: str, *, owner_id: str | None = None
        ) -> None:
            raise RepositoryError("internal-db-host-secret-connection-string")

    assert isinstance(FailingRepo(), ProjectRepository) is False
    failing_app = create_app()
    failing_app.dependency_overrides[get_project_repository] = lambda: FailingRepo()
    failing_client = TestClient(failing_app, raise_server_exceptions=False)
    err_res = failing_client.get("/api/projects/proj_123")
    assert err_res.status_code == 500
    assert err_res.json()["error"]["code"] == "REPOSITORY_ERROR"
    assert "secret-connection-string" not in err_res.text
