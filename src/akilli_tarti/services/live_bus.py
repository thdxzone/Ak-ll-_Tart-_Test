import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

_SUBSCRIBER_QUEUE_SIZE = 200
_LATCHED_EVENT_TYPES = frozenset({"scan_status", "reading"})


@dataclass(frozen=True)
class LiveEvent:
    type: str
    data: dict[str, Any]


class LiveBus:
    """Canlı olayları SSE abonelerine dağıtır; yeni aboneye son durumu hemen gönderir."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[LiveEvent]] = set()
        self._latest: dict[str, LiveEvent] = {}

    def publish(self, event_type: str, data: dict[str, Any]) -> None:
        event = LiveEvent(event_type, data)
        if event_type in _LATCHED_EVENT_TYPES:
            self._latest[event_type] = event
        for queue in self._subscribers:
            if queue.full():
                logger.warning("Yavaş SSE abonesi, olay atlandı: %s", event_type)
                continue
            queue.put_nowait(event)

    def latest(self, event_type: str) -> LiveEvent | None:
        return self._latest.get(event_type)

    @asynccontextmanager
    async def subscribe(self) -> AsyncIterator[asyncio.Queue[LiveEvent]]:
        queue: asyncio.Queue[LiveEvent] = asyncio.Queue(maxsize=_SUBSCRIBER_QUEUE_SIZE)
        for event in self._latest.values():
            queue.put_nowait(event)
        self._subscribers.add(queue)
        try:
            yield queue
        finally:
            self._subscribers.discard(queue)
