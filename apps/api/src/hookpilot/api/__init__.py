"""API v1 router aggregation."""

from fastapi import APIRouter

from hookpilot.api.routes.dlq import router as dlq_router
from hookpilot.api.routes.endpoints import router as endpoints_router
from hookpilot.api.routes.events import router as events_router
from hookpilot.api.routes.health import router as health_router
from hookpilot.api.routes.ingest import router as ingest_router
from hookpilot.api.routes.simulator import router as simulator_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(endpoints_router)
api_router.include_router(ingest_router)
api_router.include_router(events_router)
api_router.include_router(dlq_router)
api_router.include_router(simulator_router)
