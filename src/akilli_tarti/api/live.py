import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse

from akilli_tarti.api.deps import AccountDep, ContainerDep
from akilli_tarti.services.ingest import ScannerBusyError
from akilli_tarti.services.live_bus import LiveBus, LiveEvent

router = APIRouter(prefix="/api", tags=["canlı"])

_KEEPALIVE_SECONDS = 15


@router.post("/scan/start")
async def start_scan(account: AccountDep, container: ContainerDep) -> dict[str, bool]:
    try:
        container.ingest.start_session(account.id, container.config.scan_session_seconds)
    except ScannerBusyError as error:
        raise HTTPException(409, str(error)) from None
    return {"scanning": True}


@router.post("/scan/stop")
async def stop_scan(account: AccountDep, container: ContainerDep) -> dict[str, bool]:
    await container.ingest.stop_session(account.id)
    return {"scanning": False}


@router.get("/live")
async def live_stream(request: Request, account: AccountDep, container: ContainerDep) -> StreamingResponse:
    return StreamingResponse(
        _event_stream(request, container.bus, account.id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _event_stream(request: Request, bus: LiveBus, account_id: int) -> AsyncIterator[str]:
    async with bus.subscribe(account_id) as queue:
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
