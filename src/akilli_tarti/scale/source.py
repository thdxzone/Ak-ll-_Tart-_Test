from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Advertisement:
    raw: bytes
    rssi: int | None


class ScaleSource(Protocol):
    name: str

    def advertisements(self) -> AsyncIterator[Advertisement]:
        """Tartı paketlerini (birleştirilmiş 15 bayt) sonsuz akış olarak üretir."""
        ...
