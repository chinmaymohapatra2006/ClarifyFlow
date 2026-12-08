"""Centralized application settings loaded from environment variables."""

import json
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration with fail-secure production, persistence, and AI checks."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="clarifyflow-backend")
    app_version: str = Field(default="0.1.0")
    environment: Literal["development", "staging", "production", "test"] = Field(
        default="development"
    )
    log_level: str = Field(default="INFO")
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    # Persistence & Auth configuration
    storage_backend: Literal["memory", "supabase"] = Field(default="memory")
    supabase_url: str | None = Field(default=None, repr=False)
    supabase_publishable_key: str | None = Field(default=None, repr=False)
    supabase_timeout_seconds: float = Field(default=10.0, gt=0.0, le=60.0)

    # Administrative / migration credentials (never used for ordinary user CRUD)
    supabase_service_role_key: str | None = Field(default=None, repr=False)
    database_url: str | None = Field(default=None, repr=False)

    # Shared AI Provider Infrastructure configuration
    ai_primary_provider: Literal["gemini", "groq", "mock"] = Field(default="gemini")
    ai_fallback_provider: Literal["groq", "gemini"] | None = Field(default="groq")
    ai_enable_fallback: bool = Field(default=True)

    gemini_api_key: str | None = Field(default=None, repr=False)
    gemini_model: str = Field(default="gemini-2.5-flash")

    groq_api_key: str | None = Field(default=None, repr=False)
    groq_model: str = Field(default="meta-llama/llama-4-scout-17b-16e-instruct")

    ai_request_timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    ai_max_retries: int = Field(default=2, ge=0, le=5)
    ai_max_input_chars: int = Field(default=80000, ge=100, le=200000)
    ai_max_input_messages: int = Field(default=20, ge=1, le=100)
    ai_max_output_tokens: int = Field(default=2048, ge=64, le=16384)
    ai_max_concurrent_requests: int = Field(default=3, ge=1, le=20)
    ai_mock_mode: bool = Field(default=False)
    workflow_max_active_operations: int = Field(default=3, ge=1, le=20)
    workflow_allow_optional_ai_wording: bool = Field(default=True)

    # HTTP security, body limits, and single-instance rate-limiting controls
    enable_api_docs: bool | None = Field(default=None)
    max_request_body_bytes: int = Field(default=262144, ge=4096, le=5242880)
    rate_limit_enabled: bool = Field(default=True)
    ai_rate_limit_max_requests: int = Field(default=20, ge=1, le=1000)
    ai_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    write_rate_limit_max_requests: int = Field(default=60, ge=1, le=5000)
    write_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    read_rate_limit_max_requests: int = Field(default=180, ge=1, le=10000)
    read_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        """Parse comma-separated or JSON-array CORS origins from environment variables."""
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                try:
                    parsed = json.loads(stripped)
                    if isinstance(parsed, list):
                        return [str(origin).strip() for origin in parsed if str(origin).strip()]
                except json.JSONDecodeError:
                    pass
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        return value

    @field_validator(
        "supabase_url",
        "supabase_publishable_key",
        "gemini_api_key",
        "groq_api_key",
        mode="before",
    )
    @classmethod
    def empty_string_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("ai_fallback_provider", mode="before")
    @classmethod
    def normalize_fallback_provider(cls, value: str | None) -> str | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def validate_runtime_configuration(self) -> "Settings":
        """Fail securely when production or persistence settings are unsafe."""
        if self.environment in {"production", "staging"} and self.storage_backend == "memory":
            raise ValueError(
                "In-memory storage cannot be used in production or staging environments. "
                "Configure storage_backend='supabase' with valid Supabase credentials."
            )
        if self.storage_backend == "supabase":
            if not self.supabase_url or not self.supabase_publishable_key:
                raise ValueError(
                    "storage_backend='supabase' requires both SUPABASE_URL and "
                    "SUPABASE_PUBLISHABLE_KEY."
                )
        if self.environment in {"production", "staging"} and (
            self.ai_mock_mode or self.ai_primary_provider == "mock"
        ):
            raise ValueError(
                "Mock AI provider cannot be enabled in production or staging environments."
            )
        if self.environment in {"production", "staging"}:
            if not self.cors_origins or any(origin == "*" for origin in self.cors_origins):
                raise ValueError(
                    "Wildcard or empty CORS_ORIGINS is not permitted in production or staging."
                )
            if self.supabase_url and not self.supabase_url.lower().startswith("https://"):
                raise ValueError(
                    "SUPABASE_URL must use HTTPS in production or staging environments."
                )
        return self

    @property
    def resolved_docs_enabled(self) -> bool:
        """Disable OpenAPI/Swagger UI in production unless explicitly enabled."""
        if self.enable_api_docs is not None:
            return self.enable_api_docs
        return self.environment != "production"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
