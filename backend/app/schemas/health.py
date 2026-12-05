"""Health check response schema."""

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Response contract for GET /api/health."""

    status: Literal["ok"] = Field(default="ok")
    service: str = Field(..., examples=["clarifyflow-backend"])
    version: str = Field(..., examples=["0.1.0"])
