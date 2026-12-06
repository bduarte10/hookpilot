"""Health check route."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from hookpilot import __version__
from hookpilot.config import Settings, get_settings
from hookpilot.db import session as db_session
from hookpilot.schemas.health import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, operation_id="getHealth")
async def get_health(settings: Settings = Depends(get_settings)) -> HealthResponse:  # noqa: B008
    """Return service and PostgreSQL connectivity status."""
    db_status = await db_session.check_db_connection(settings.database_url)
    return HealthResponse(
        status="ok" if db_status == "connected" else "degraded",
        service=settings.app_name,
        version=__version__,
        environment=settings.environment,
        database=db_status,
        timestamp=datetime.now(UTC),
    )
