import asyncio
import logging
from collections import defaultdict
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
    """Canlı olayları yalnızca ilgili hesabın SSE abonelerine dağıtır.

    Yeni aboneye o hesabın son tarama durumu ve son okuması hemen gönderilir.
    """

    def __init__(self) -> None:
        self._subscribers: dict[int, set[asyncio.Queue[LiveEvent]]] = defaultdict(set)
        self._latest: dict[int, dict[str, LiveEvent]] = defaultdict(dict)

    def publish(self, account_id: int, event_type: str, data: dict[str, Any]) -> None:
        event = LiveEvent(event_type, data)
        if event_type in _LATCHED_EVENT_TYPES:
            self._latest[account_id][event_type] = event
        for queue in self._subscribers.get(account_id, ()):
            if queue.full():
                logger.warning("Yavaş SSE abonesi, olay atlandı: %s", event_type)
                continue
            queue.put_nowait(event)

    @asynccontextmanager
    async def subscribe(self, account_id: int) -> AsyncIterator[asyncio.Queue[LiveEvent]]:
        queue: asyncio.Queue[LiveEvent] = asyncio.Queue(maxsize=_SUBSCRIBER_QUEUE_SIZE)
        for event in self._latest.get(account_id, {}).values():
            queue.put_nowait(event)
        self._subscribers[account_id].add(queue)
        try:
            yield queue
        finally:
            self._subscribers[account_id].discard(queue)
