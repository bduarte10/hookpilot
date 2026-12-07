"""FastAPI application entrypoint."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from hookpilot import __version__
from hookpilot.api import api_router
from hookpilot.config import get_settings
from hookpilot.services.worker import DeliveryWorker


def create_app(*, enable_worker: bool | None = None) -> FastAPI:
    """Create and configure the HookPilot FastAPI application."""
    settings = get_settings()
    should_run_worker = (
        settings.enable_background_worker if enable_worker is None else enable_worker
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        worker: DeliveryWorker | None = None
        if should_run_worker:
            worker = DeliveryWorker(
                poll_interval_seconds=settings.worker_poll_interval_seconds,
                timeout_seconds=settings.delivery_timeout_seconds,
            )
            worker.start()
        try:
            yield
        finally:
            if worker is not None:
                await worker.stop()

    application = FastAPI(
        title=settings.app_name,
        version=__version__,
        description="Customer Integration & Webhook Control Plane API",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router, prefix="/api/v1")
    return application


app = create_app()
