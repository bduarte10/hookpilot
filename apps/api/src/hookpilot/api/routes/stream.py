"""Server-Sent Events (SSE) live stream of Control Plane activity."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from hookpilot.services.event_bus import event_bus
from hookpilot.services.time_utils import utc_now

router = APIRouter(prefix="/stream", tags=["stream"])


@router.get("/events", operation_id="streamEvents")
async def stream_events(request: Request) -> StreamingResponse:
    """Stream live ingestion, delivery, drift, and replay events over SSE."""

    async def _event_generator() -> AsyncIterator[str]:
        connected_payload = json.dumps({"status": "connected", "timestamp": utc_now().isoformat()})
        yield f"event: connected\ndata: {connected_payload}\n\n"

        async with event_bus.subscribe() as queue:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15.0)
                    event_name = str(message.get("event", "message"))
                    payload = json.dumps(message)
                    yield f"event: {event_name}\ndata: {payload}\n\n"
                except TimeoutError:
                    yield ": keepalive\n\n"

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
