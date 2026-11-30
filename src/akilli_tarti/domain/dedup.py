from collections.abc import Iterable
from datetime import datetime, timedelta

PacketKey = tuple[str, int]


class DuplicateGuard:
    """Kilitli paket tekrarlarını eler.

    Sıra no 1 bayttır ve 255'ten sonra başa döner; bu yüzden aynı MAC + sıra no
    yalnızca `window` süresi içinde tekrar gelirse tekrar sayılır.
    """

    def __init__(self, window: timedelta) -> None:
        self._window = window
        self._last_seen: dict[PacketKey, datetime] = {}

    def seed(self, entries: Iterable[tuple[str, int, datetime]]) -> None:
        for mac, sequence_no, seen_at in entries:
            self._last_seen[(mac, sequence_no)] = seen_at

    def register(self, mac: str, sequence_no: int, seen_at: datetime) -> bool:
        """Paket pencere içinde ilk kez görülüyorsa True döner."""
        key = (mac, sequence_no)
        previous = self._last_seen.get(key)
        self._last_seen[key] = seen_at
        self._forget_older_than(seen_at - self._window)
        return previous is None or seen_at - previous > self._window

    def _forget_older_than(self, threshold: datetime) -> None:
        expired = [key for key, seen_at in self._last_seen.items() if seen_at < threshold]
        for key in expired:
            del self._last_seen[key]
