"""Production preflight readiness and fail-secure configuration verifier.

Runs deterministic fail-secure boot checks without calling external AI or DB APIs.
Pass `--strict-env` before deploying to verify the active environment configuration
(never prints secret values).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

REQUIRED_MIGRATIONS = (
    "0001_initial_projects_and_sources.sql",
    "0002_engine3_clarifications_and_decisions.sql",
    "0003_engine3_reconciliation.sql",
    "0004_engine4_project_briefs.sql",
    "0005_security_and_integrity_hardening.sql",
    "0006_persistent_extraction_ambiguity_workflow.sql",
    "0007_audit_remediation_integrity_and_rpcs.sql",
)


def verify_migrations_present() -> None:
    """Confirm all ordered Supabase SQL migrations exist."""
    mig_dir = REPO_ROOT / "supabase" / "migrations"
    for filename in REQUIRED_MIGRATIONS:
        path = mig_dir / filename
        if not path.is_file():
            raise RuntimeError(f"Missing required Supabase migration: {path}")


def verify_fail_secure_boot() -> None:
    """Confirm production mode rejects insecure settings and boots cleanly with safe values."""
    for label, kwargs in (
        ("memory_storage", {"environment": "production", "storage_backend": "memory"}),
        (
            "mock_ai",
            {
                "environment": "production",
                "storage_backend": "supabase",
                "supabase_url": "https://example.supabase.co",
                "supabase_publishable_key": "sb_pub",
                "cors_origins": ["https://clarifyflow.app"],
                "ai_mock_mode": True,
            },
        ),
        (
            "wildcard_cors",
            {
                "environment": "production",
                "storage_backend": "supabase",
                "supabase_url": "https://example.supabase.co",
                "supabase_publishable_key": "sb_pub",
                "cors_origins": ["*"],
            },
        ),
        (
            "non_https_supabase",
            {
                "environment": "production",
                "storage_backend": "supabase",
                "supabase_url": "http://example.supabase.co",
                "supabase_publishable_key": "sb_pub",
                "cors_origins": ["https://clarifyflow.app"],
            },
        ),
    ):
        try:
            Settings(_env_file=None, **kwargs)  # type: ignore[arg-type]
        except ValueError:
            continue
        raise RuntimeError(f"Fail-secure check failed: '{label}' was unexpectedly accepted.")

    prod_settings = Settings(
        _env_file=None,
        environment="production",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_preflight_placeholder",
        cors_origins=["https://clarifyflow.example.com"],
        gemini_api_key="preflight-placeholder",
    )
    app = create_app(prod_settings)
    client = TestClient(app)

    health = client.get("/api/health")
    if health.status_code != 200 or health.json().get("status") != "ok":
        raise RuntimeError(f"Production /api/health check failed: {health.status_code}")

    ready = client.get("/api/health/ready")
    if ready.status_code != 200 or ready.json().get("status") != "ready":
        raise RuntimeError(f"Production /api/health/ready check failed: {ready.status_code}")

    if client.get("/api/health/ai").status_code != 401:
        raise RuntimeError("Production /api/health/ai failed to enforce authentication.")

    if client.get("/docs").status_code != 404:
        raise RuntimeError("Production OpenAPI /docs is unexpectedly exposed.")


def verify_live_environment() -> None:
    """Validate actual active environment variables without printing any secret values."""
    settings = Settings()
    missing: list[str] = []
    if settings.environment != "production":
        missing.append("ENVIRONMENT=production")
    if settings.storage_backend != "supabase":
        missing.append("STORAGE_BACKEND=supabase")
    if not settings.supabase_url:
        missing.append("SUPABASE_URL")
    if not settings.supabase_publishable_key:
        missing.append("SUPABASE_PUBLISHABLE_KEY")
    if not settings.gemini_api_key:
        missing.append("GEMINI_API_KEY")
    if any("localhost" in o or "127.0.0.1" in o for o in settings.cors_origins):
        missing.append("CORS_ORIGINS (contains localhost)")
    if missing:
        raise RuntimeError(
            "Production environment variables incomplete: " + ", ".join(missing)
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="ClarifyFlow production preflight verification")
    parser.add_argument(
        "--strict-env",
        action="store_true",
        help="Validate active backend/.env variables for production deployment.",
    )
    args = parser.parse_args()

    verify_migrations_present()
    verify_fail_secure_boot()
    if args.strict_env:
        verify_live_environment()
    print("ClarifyFlow production preflight checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
