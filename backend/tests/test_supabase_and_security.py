"""Security, configuration, migration, RLS-policy, and Supabase adapter tests."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.auth import verify_supabase_access_token
from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.base import (
    RepositoryConflictError,
    RepositoryUnavailableError,
)
from app.db.dependencies import get_project_repository
from app.db.memory import InMemoryProjectRepository
from app.db.supabase_repo import SupabaseProjectRepository
from app.main import create_app
from app.schemas import Project, SourceRecord, SourceType, WorkflowStatus


def test_fail_secure_settings_reject_insecure_combinations() -> None:
    with pytest.raises(ValueError, match="production or staging"):
        Settings(environment="production", storage_backend="memory")

    with pytest.raises(ValueError, match="SUPABASE_URL"):
        Settings(
            environment="development",
            storage_backend="supabase",
            supabase_url=None,
            supabase_publishable_key="anon-key",
        )

    valid_supabase = Settings(
        environment="production",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_demo",
    )
    assert valid_supabase.storage_backend == "supabase"


def test_migration_sql_defines_tables_constraints_indexes_rls_and_atomic_rpc() -> None:
    migration_path = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "0001_initial_projects_and_sources.sql"
    )
    sql = migration_path.read_text(encoding="utf-8").lower()

    assert "create table if not exists public.projects" in sql
    assert "create table if not exists public.project_sources" in sql
    assert "references auth.users (id) on delete cascade" in sql
    assert "references public.projects (id) on delete cascade" in sql
    assert "alter table public.projects enable row level security" in sql
    assert "alter table public.projects force row level security" in sql
    assert "alter table public.project_sources enable row level security" in sql
    assert "alter table public.project_sources force row level security" in sql
    assert "owner_id = auth.uid()" in sql
    assert "create or replace function public.create_project_with_sources" in sql
    assert "security invoker" in sql
    assert "idx_projects_owner_updated" in sql
    assert "idx_project_sources_project_created" in sql


def test_supabase_token_verification_handles_valid_expired_and_unavailable() -> None:
    settings = Settings(
        environment="test",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_test",
    )

    async def run() -> None:
        # Valid token
        ok_transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={"id": "user-a-uuid", "email": "usera@example.com"},
            )
        )
        user = await verify_supabase_access_token("valid-jwt", settings, transport=ok_transport)
        assert user.user_id == "user-a-uuid"
        assert user.email == "usera@example.com"

        # Expired / invalid token -> 401
        bad_transport = httpx.MockTransport(
            lambda request: httpx.Response(401, json={"message": "JWT expired"})
        )
        with pytest.raises(AppError) as exc_info:
            await verify_supabase_access_token("expired-jwt", settings, transport=bad_transport)
        assert exc_info.value.status_code == 401

        # Network error -> 503
        def raise_err(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused", request=request)

        down_transport = httpx.MockTransport(raise_err)
        with pytest.raises(AppError) as down_exc:
            await verify_supabase_access_token("any-jwt", settings, transport=down_transport)
        assert down_exc.value.status_code == 503

    asyncio.run(run())


def test_persistent_mode_rejects_missing_or_malformed_bearer_tokens() -> None:
    settings = Settings(
        environment="test",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_test",
    )
    app = create_app(settings)
    client = TestClient(app, raise_server_exceptions=False)

    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/projects", headers={"Authorization": "Basic abc"}).status_code == 401
    assert client.get("/api/projects", headers={"Authorization": "Bearer   "}).status_code == 401

    mode_res = client.get("/api/config/storage-mode")
    assert mode_res.status_code == 200
    assert mode_res.json() == {"storage_backend": "supabase", "auth_required": True}


def test_cross_user_isolation_user_a_vs_user_b() -> None:
    from app.core.auth import AuthenticatedUser, get_current_user

    shared_repo = InMemoryProjectRepository()
    settings = Settings(
        environment="test",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_test",
    )
    app = create_app(settings)
    app.dependency_overrides[get_project_repository] = lambda: shared_repo

    current_identity = {"user_id": "user-a", "token": "token-a"}
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=current_identity["user_id"],
        access_token=current_identity["token"],
    )
    client = TestClient(app, raise_server_exceptions=False)

    # User A creates a project + source (even attempting to spoof owner_id in payload is ignored)
    create_res = client.post(
        "/api/projects",
        json={
            "title": "User A Private Project",
            "category": "website_development",
            "owner_id": "user-b",
            "sources": [{"source_type": "written_message", "content": "Secret client note"}],
        },
    )
    assert create_res.status_code == 201
    proj_a = create_res.json()
    assert proj_a["owner_id"] == "user-a"
    pid_a = proj_a["project_id"]
    src_a_id = proj_a["sources"][0]["source_id"]

    # User A can read User A's project
    assert client.get(f"/api/projects/{pid_a}").status_code == 200

    # Switch active authenticated identity to User B
    current_identity["user_id"] = "user-b"
    current_identity["token"] = "token-b"

    # User B creates their own project
    proj_b_res = client.post(
        "/api/projects",
        json={"title": "User B Project", "category": "software_development"},
    )
    assert proj_b_res.status_code == 201
    pid_b = proj_b_res.json()["project_id"]
    assert client.get(f"/api/projects/{pid_b}").status_code == 200

    # User B listing does NOT include User A's project
    list_b = client.get("/api/projects").json()
    assert [item["project_id"] for item in list_b["items"]] == [pid_b]

    # User B cannot read, edit, delete, or attach/edit/delete sources on User A's project
    assert client.get(f"/api/projects/{pid_a}").status_code == 404
    assert client.patch(f"/api/projects/{pid_a}", json={"title": "Hijacked"}).status_code == 404
    assert client.delete(f"/api/projects/{pid_a}").status_code == 404
    assert client.get(f"/api/projects/{pid_a}/sources").status_code == 404
    assert (
        client.post(
            f"/api/projects/{pid_a}/sources",
            json={"source_type": "written_message", "content": "Injected"},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/projects/{pid_a}/sources/{src_a_id}",
            json={"content": "Tampered"},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/projects/{pid_a}/sources/{src_a_id}").status_code == 404


def test_supabase_repository_uses_user_jwt_atomic_rpc_and_revision_checks() -> None:
    now = datetime.now(UTC)
    captured_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.append(dict(request.headers))

        if request.url.path.endswith("/rpc/create_project_with_sources"):
            body = json.loads(request.content.decode("utf-8"))
            assert body["p_project_id"] == "proj_1"
            assert len(body["p_sources"]) == 1
            return httpx.Response(
                200,
                json={
                    "project_id": "proj_1",
                    "owner_id": "user-a",
                    "title": "Store",
                    "description": "",
                    "category": "website_development",
                    "workflow_status": "input_added",
                    "revision": 1,
                    "analysis_stale": False,
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                    "sources": [
                        {
                            "source_id": "src_1",
                            "project_id": "proj_1",
                            "source_type": "written_message",
                            "title": None,
                            "content": "Build store",
                            "entered_by": "freelancer",
                            "client_confirmation": "unverified",
                            "evidence_origin": "client_direct",
                            "source_date": None,
                            "created_at": now.isoformat(),
                            "updated_at": now.isoformat(),
                            "revision": 1,
                        }
                    ],
                },
            )

        if request.url.path.endswith("/projects") and request.method == "GET":
            if "project_sources" in str(request.url):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": "proj_1",
                            "owner_id": "user-a",
                            "title": "Store",
                            "description": "",
                            "category": "website_development",
                            "workflow_status": "input_added",
                            "revision": 1,
                            "analysis_stale": False,
                            "created_at": now.isoformat(),
                            "updated_at": now.isoformat(),
                            "project_sources": [{"count": 1}],
                        }
                    ],
                )
            return httpx.Response(200, json=[{"id": "proj_1"}])

        if request.url.path.endswith("/project_sources") and request.method == "PATCH":
            if "revision=eq.99" in str(request.url):
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=[])

        if request.url.path.endswith("/project_sources") and request.method == "GET":
            return httpx.Response(200, json=[{"id": "src_1"}])

        return httpx.Response(404, json=[])

    repo = SupabaseProjectRepository(
        supabase_url="https://example.supabase.co",
        publishable_key="sb_publishable_key",
        access_token="user-a-jwt-token",
        transport=httpx.MockTransport(handler),
    )

    async def run() -> None:
        src = SourceRecord(
            source_id="src_1",
            project_id="proj_1",
            source_type=SourceType.WRITTEN_MESSAGE,
            content="Build store",
            entered_by="freelancer",
            created_at=now,
            updated_at=now,
        )
        proj = Project(
            project_id="proj_1",
            owner_id="user-a",
            title="Store",
            category="website_development",
            workflow_status=WorkflowStatus.INPUT_ADDED,
            created_at=now,
            updated_at=now,
            sources=[src],
        )

        created = await repo.create_project(proj)
        assert created.project_id == "proj_1"
        assert captured_headers[0]["apikey"] == "sb_publishable_key"
        assert captured_headers[0]["authorization"] == "Bearer user-a-jwt-token"

        summaries = await repo.list_project_summaries()
        assert len(summaries) == 1
        assert summaries[0].source_count == 1

        with pytest.raises(RepositoryConflictError):
            await repo.update_source(
                "proj_1",
                src.model_copy(update={"revision": 2}),
                expected_revision=99,
            )

        # Network outage maps cleanly to RepositoryUnavailableError
        def fail_connect(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("db down", request=req)

        down_repo = SupabaseProjectRepository(
            supabase_url="https://example.supabase.co",
            publishable_key="sb_publishable_key",
            access_token="user-a-jwt-token",
            transport=httpx.MockTransport(fail_connect),
        )
        with pytest.raises(RepositoryUnavailableError):
            await down_repo.get_project("proj_1")

    asyncio.run(run())
