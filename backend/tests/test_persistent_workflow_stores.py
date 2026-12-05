"""Supabase PostgREST persistence and RLS migration tests for E1, E2, and workflow ledger."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings
from app.db.dependencies import get_project_repository
from app.db.supabase_repo import SupabaseProjectRepository
from app.db.workflow_stores import (
    SupabaseAmbiguityRunStore,
    SupabaseExtractionRunStore,
    SupabaseWorkflowLedger,
    _SharedFlightCoordinator,
)
from app.main import create_app
from app.orchestration.workflow_ledger import get_workflow_ledger
from app.providers import AIProviderKind
from app.schemas.ambiguity import AmbiguityAnalysisResult, AmbiguityAnalysisSummary
from app.schemas.extraction import ExtractionRunResult
from app.services.ambiguity_service import get_ambiguity_run_store
from app.services.extraction_service import get_extraction_run_store


def test_supabase_e1_e2_and_workflow_ledger_persist_across_instance_restart() -> None:
    db_tables: dict[str, list[dict[str, Any]]] = {
        "extraction_runs": [],
        "ambiguity_runs": [],
        "workflow_run_ledger": [],
    }
    headers_seen: list[dict[str, str]] = []

    def postgrest_handler(req: httpx.Request) -> httpx.Response:
        headers_seen.append(dict(req.headers))
        path = req.url.path.removeprefix("/rest/v1/")

        if path == "extraction_runs" and req.method == "POST":
            payload = json.loads(req.content.decode("utf-8"))
            db_tables["extraction_runs"].append(payload)
            return httpx.Response(201, json=[])

        if path == "extraction_runs" and req.method == "GET":
            pid = req.url.params.get("project_id", "").removeprefix("eq.")
            rows = [r for r in db_tables["extraction_runs"] if r["project_id"] == pid]
            rows = list(reversed(rows)) if "desc" in req.url.params.get("order", "") else rows
            limit = req.url.params.get("limit")
            if limit:
                rows = rows[: int(limit)]
            return httpx.Response(200, json=rows)

        if path == "ambiguity_runs" and req.method == "POST":
            payload = json.loads(req.content.decode("utf-8"))
            db_tables["ambiguity_runs"].append(payload)
            return httpx.Response(201, json=[])

        if path == "ambiguity_runs" and req.method == "GET":
            pid = req.url.params.get("project_id", "").removeprefix("eq.")
            rows = [r for r in db_tables["ambiguity_runs"] if r["project_id"] == pid]
            rows = list(reversed(rows)) if "desc" in req.url.params.get("order", "") else rows
            limit = req.url.params.get("limit")
            if limit:
                rows = rows[: int(limit)]
            return httpx.Response(200, json=rows)

        if path == "workflow_run_ledger" and req.method == "POST":
            payload = json.loads(req.content.decode("utf-8"))
            db_tables["workflow_run_ledger"].append(payload)
            return httpx.Response(201, json=[])

        if path == "workflow_run_ledger" and req.method == "PATCH":
            pid = req.url.params.get("project_id", "").removeprefix("eq.")
            run_id_eq = req.url.params.get("run_id")
            stage_eq = req.url.params.get("stage")
            is_cur_eq = req.url.params.get("is_current")
            patch_body = json.loads(req.content.decode("utf-8"))
            for row in db_tables["workflow_run_ledger"]:
                if row["project_id"] != pid:
                    continue
                if run_id_eq and row["run_id"] != run_id_eq.removeprefix("eq."):
                    continue
                if stage_eq and row["stage"] != stage_eq.removeprefix("eq."):
                    continue
                if is_cur_eq and str(row["is_current"]).lower() != is_cur_eq.removeprefix("eq."):
                    continue
                row.update(patch_body)
            return httpx.Response(204)

        if path == "workflow_run_ledger" and req.method == "GET":
            pid = req.url.params.get("project_id", "").removeprefix("eq.")
            rows = [r for r in db_tables["workflow_run_ledger"] if r["project_id"] == pid]
            rows = list(reversed(rows))
            limit = req.url.params.get("limit")
            if limit:
                rows = rows[: int(limit)]
            return httpx.Response(200, json=rows)

        return httpx.Response(404, json=[])

    transport = httpx.MockTransport(postgrest_handler)
    now = datetime.now(UTC)

    async def verify() -> None:
        # Instance #1 saves Engine 1, Engine 2, and workflow ledger run
        coord1 = _SharedFlightCoordinator()
        ext_store1 = SupabaseExtractionRunStore(
            supabase_url="https://demo.supabase.co",
            publishable_key="sb_pub",
            access_token="user-a-jwt",
            transport=transport,
            coordinator=coord1,
        )
        amb_store1 = SupabaseAmbiguityRunStore(
            supabase_url="https://demo.supabase.co",
            publishable_key="sb_pub",
            access_token="user-a-jwt",
            transport=transport,
            coordinator=coord1,
        )
        ledger1 = SupabaseWorkflowLedger(
            supabase_url="https://demo.supabase.co",
            publishable_key="sb_pub",
            access_token="user-a-jwt",
            transport=transport,
            coordinator=coord1,
        )

        ext_run = ExtractionRunResult(
            run_id="ext_persist_1",
            project_id="proj_persist",
            extraction_status="completed",
            source_fingerprint="fp_1",
            source_revisions={"SRC-1": 1},
            analyzed_source_count=1,
            provider=AIProviderKind.GEMINI,
            model="gemini-2.5-flash",
            prompt_version="extract-v2",
            created_at=now,
        )
        await ext_store1.save_run("user-a-uuid", ext_run)

        amb_run = AmbiguityAnalysisResult(
            analysis_id="amb_persist_1",
            project_id="proj_persist",
            project_category="website_development",
            extraction_run_id="ext_persist_1",
            analysis_status="completed",
            source_fingerprint="fp_1",
            source_revisions={"SRC-1": 1},
            provider=AIProviderKind.GEMINI,
            model="gemini-2.5-flash",
            prompt_version="ambiguity-v2",
            summary=AmbiguityAnalysisSummary(),
            created_at=now,
        )
        await amb_store1.save_run("user-a-uuid", amb_run)

        op_id = await ledger1.try_start_operation(
            owner_id="user-a-uuid",
            project_id="proj_persist",
            stage="extraction",
            source_fingerprint="fp_1",
        )
        await ledger1.complete_operation(
            owner_id="user-a-uuid",
            project_id="proj_persist",
            op_id=op_id,
            stage="extraction",
            actual_run_id="ext_persist_1",
            provider="gemini",
            model="gemini-2.5-flash",
            prompt_version="extract-v2",
        )

        # Simulate backend restart with completely fresh coordinator and stores (Instance #2)
        coord2 = _SharedFlightCoordinator()
        ext_store2 = SupabaseExtractionRunStore(
            supabase_url="https://demo.supabase.co",
            publishable_key="sb_pub",
            access_token="user-a-jwt",
            transport=transport,
            coordinator=coord2,
        )
        amb_store2 = SupabaseAmbiguityRunStore(
            supabase_url="https://demo.supabase.co",
            publishable_key="sb_pub",
            access_token="user-a-jwt",
            transport=transport,
            coordinator=coord2,
        )
        ledger2 = SupabaseWorkflowLedger(
            supabase_url="https://demo.supabase.co",
            publishable_key="sb_pub",
            access_token="user-a-jwt",
            transport=transport,
            coordinator=coord2,
        )

        loaded_ext = await ext_store2.get_latest_run("user-a-uuid", "proj_persist")
        assert loaded_ext is not None
        assert loaded_ext.run_id == "ext_persist_1"
        assert "Persisted in Supabase PostgreSQL" in loaded_ext.storage_notice

        loaded_amb = await amb_store2.get_latest_run("user-a-uuid", "proj_persist")
        assert loaded_amb is not None
        assert loaded_amb.analysis_id == "amb_persist_1"
        assert "Persisted in Supabase PostgreSQL" in loaded_amb.storage_notice

        recent = await ledger2.get_recent_runs(
            owner_id="user-a-uuid", project_id="proj_persist"
        )
        assert len(recent) == 1
        assert recent[0].run_id == "ext_persist_1"
        assert recent[0].status == "completed"
        assert recent[0].is_current is True

    asyncio.run(verify())
    assert headers_seen[0]["authorization"] == "Bearer user-a-jwt"
    assert headers_seen[0]["apikey"] == "sb_pub"


def test_dependency_wiring_uses_supabase_stores_when_supabase_repo_active() -> None:
    settings = Settings(
        environment="production",
        storage_backend="supabase",
        supabase_url="https://demo.supabase.co",
        supabase_publishable_key="sb_pub",
        cors_origins=["https://clarifyflow.app"],
    )
    user = AuthenticatedUser(user_id="user-a", access_token="jwt-token")
    supa_repo = SupabaseProjectRepository(
        supabase_url="https://demo.supabase.co",
        publishable_key="sb_pub",
        access_token="jwt-token",
    )

    assert isinstance(
        get_extraction_run_store(settings, user, supa_repo),
        SupabaseExtractionRunStore,
    )
    assert isinstance(
        get_ambiguity_run_store(settings, user, supa_repo),
        SupabaseAmbiguityRunStore,
    )
    assert isinstance(
        get_workflow_ledger(settings, user, supa_repo),
        SupabaseWorkflowLedger,
    )

    # Confirm migration 0006 creates persistent RLS-enforced tables & staleness trigger
    mig6 = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "0006_persistent_extraction_ambiguity_workflow.sql"
    )
    sql = mig6.read_text(encoding="utf-8").lower()
    for table in ("extraction_runs", "ambiguity_runs", "workflow_run_ledger"):
        assert f"create table if not exists public.{table}" in sql
        assert f"alter table public.{table} enable row level security" in sql
        assert f"alter table public.{table} force row level security" in sql
        assert f"revoke all on table public.{table} from anon" in sql
    assert "trg_sources_mark_e1_e2_stale" in sql

    app = create_app(settings)
    assert get_project_repository not in app.dependency_overrides
    assert get_current_user not in app.dependency_overrides
