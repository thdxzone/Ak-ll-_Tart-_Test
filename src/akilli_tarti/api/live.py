import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse

from akilli_tarti.api.deps import ContainerDep
from akilli_tarti.services.live_bus import LiveBus, LiveEvent

router = APIRouter(prefix="/api", tags=["canlı"])

_KEEPALIVE_SECONDS = 15


@router.post("/scan/start")
async def start_scan(container: ContainerDep) -> dict[str, bool]:
    container.ingest.start_session()
    return {"scanning": True}


@router.post("/scan/stop")
async def stop_scan(container: ContainerDep) -> dict[str, bool]:
    await container.ingest.stop_session()
    return {"scanning": False}


@router.get("/live")
async def live_stream(request: Request, container: ContainerDep) -> StreamingResponse:
    return StreamingResponse(
        _event_stream(request, container.bus),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _event_stream(request: Request, bus: LiveBus) -> AsyncIterator[str]:
    async with bus.subscribe() as queue:
        while not await request.is_disconnected():
            try:
                event = await asyncio.wait_for(queue.get(), timeout=_KEEPALIVE_SECONDS)
            except TimeoutError:
                yield ": keepalive\n\n"
                continue
            yield _format_sse(event)


def _format_sse(event: LiveEvent) -> str:
    payload = json.dumps(jsonable_encoder(event.data), ensure_ascii=False)
    return f"event: {event.type}\ndata: {payload}\n\n"
