import asyncio
from collections.abc import AsyncIterator

from akilli_tarti.scale.source import Advertisement

_QUEUE_SIZE = 256


class RemoteScaleSource:
    """Tartıyı başka bir bilgisayardaki köprü programı okur; paketler HTTP ile bu kuyruğa gelir."""

    name = "remote"

    def __init__(self) -> None:
        self._queue: asyncio.Queue[Advertisement] = asyncio.Queue(maxsize=_QUEUE_SIZE)

    def submit(self, advertisement: Advertisement) -> bool:
        if self._queue.full():
            return False
        self._queue.put_nowait(advertisement)
        return True

    async def advertisements(self) -> AsyncIterator[Advertisement]:
        self._discard_stale()
        while True:
            yield await self._queue.get()

    def _discard_stale(self) -> None:
        while not self._queue.empty():
            self._queue.get_nowait()
