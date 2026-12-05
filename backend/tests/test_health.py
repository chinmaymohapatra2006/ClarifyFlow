"""Tests for health endpoint, CORS configuration, and centralized error handling."""

from fastapi.testclient import TestClient

from app.core.exceptions import AppError
from app.main import create_app


def test_health_endpoint_returns_expected_payload(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "clarifyflow-backend",
        "version": "0.1.0",
    }


def test_health_endpoint_does_not_leak_secrets(client: TestClient) -> None:
    response = client.get("/api/health")
    body = response.text

    assert "super-secret" not in body
    assert "postgresql://" not in body
    assert "gemini_api_key" not in body


def test_cors_allows_configured_frontend_origin(client: TestClient) -> None:
    response = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_centralized_app_error_handler_formats_response() -> None:
    application = create_app()

    @application.get("/api/_test-error")
    async def trigger_error() -> None:
        raise AppError("Invalid input", code="invalid_input", status_code=400)

    test_client = TestClient(application, raise_server_exceptions=False)
    response = test_client.get("/api/_test-error")

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "invalid_input",
            "message": "Invalid input",
            "details": {},
        }
    }
