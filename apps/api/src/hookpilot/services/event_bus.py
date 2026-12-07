"""Bounded in-process async pub/sub event bus for SSE live streaming."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any

from hookpilot.services.time_utils import utc_now


class EventBus:
    """Fan-out pub/sub bus using bounded queues per SSE subscriber."""

    def __init__(self, max_queue_size: int = 100) -> None:
        self._max_queue_size = max_queue_size
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

    @property
    def subscriber_count(self) -> int:
        """Return active subscriber count (useful for leak verification)."""
        return len(self._subscribers)

    @asynccontextmanager
    async def subscribe(self) -> AsyncIterator[asyncio.Queue[dict[str, Any]]]:
        """Register a bounded queue and guarantee cleanup on disconnect."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=self._max_queue_size)
        self._subscribers.add(queue)
        try:
            yield queue
        finally:
            self._subscribers.discard(queue)

    def publish(self, event_name: str, data: dict[str, Any]) -> None:
        """Publish a typed event to all active subscribers without blocking."""
        message: dict[str, Any] = {
            "event": event_name,
            "timestamp": utc_now().isoformat(),
            "data": data,
        }
        for queue in list(self._subscribers):
            if queue.full():
                with suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            with suppress(asyncio.QueueFull):
                queue.put_nowait(message)


event_bus = EventBus()
