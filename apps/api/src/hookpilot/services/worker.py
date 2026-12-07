"""Background delivery polling worker managed by FastAPI lifespan."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from hookpilot.config import get_settings
from hookpilot.db.session import get_session_factory
from hookpilot.services.delivery import process_due_deliveries

logger = logging.getLogger(__name__)


class DeliveryWorker:
    """Periodic async worker dispatching due webhook deliveries."""

    def __init__(self, poll_interval_seconds: float = 2.0, timeout_seconds: float = 5.0) -> None:
        self._poll_interval = poll_interval_seconds
        self._timeout_seconds = timeout_seconds
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        """Start the background polling loop if not already running."""
        if self._task is None:
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop(), name="hookpilot-delivery-worker")

    async def stop(self) -> None:
        """Signal the worker to stop and wait cleanly for shutdown."""
        if self._task is None:
            return
        self._stop_event.set()
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def _run_loop(self) -> None:
        settings = get_settings()
        session_factory = get_session_factory(settings.database_url)
        while not self._stop_event.is_set():
            try:
                async with session_factory() as session:
                    await process_due_deliveries(
                        session,
                        limit=50,
                        timeout_seconds=self._timeout_seconds,
                    )
            except Exception as exc:  # pragma: no cover - defensive loop guard
                logger.debug("Delivery worker poll skipped: %s", exc)

            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_interval)
