"""Top-level API router mounted under /api."""

from fastapi import APIRouter, Depends

from app.api.routes.health import router as health_router
from app.api.routes.projects import router as projects_router
from app.core.rate_limit import enforce_request_rate_limit

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
api_router.include_router(
    projects_router,
    dependencies=[Depends(enforce_request_rate_limit)],
)
