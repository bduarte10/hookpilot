"""API v1 router aggregation."""

from fastapi import APIRouter

from hookpilot.api.routes.health import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)
