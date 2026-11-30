import asyncio
import logging
from collections.abc import Callable
from contextlib import aclosing
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum

from akilli_tarti.domain.dedup import DuplicateGuard
from akilli_tarti.scale.packet import PacketError, ScalePacket, parse_packet
from akilli_tarti.scale.source import Advertisement, ScaleSource
from akilli_tarti.services.live_bus import LiveBus
from akilli_tarti.services.recording import MeasurementRecorder, RecordedMeasurement
from akilli_tarti.services.settings_store import SettingsStore

logger = logging.getLogger(__name__)

DEFAULT_SESSION_SECONDS = 90


class ScanState(StrEnum):
    IDLE = "idle"
    SCANNING = "scanning"
    DONE = "done"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    ERROR = "error"


@dataclass(frozen=True)
class SeenScale:
    mac: str
    last_seen_at: datetime
    rssi: int | None
    is_filtered_out: bool


class MeasurementIngestService:
    """Tartıyı isteğe bağlı dinler: 'başlat' ile tarama açılır, ilk kesin ölçüm kaydedilince kapanır.

    Paket akışı: çözme → MAC filtresi → canlı yayın → (kilitliyse) tekrar kontrolü ve kayıt.
    """

    def __init__(
        self,
        source: ScaleSource,
        recorder: MeasurementRecorder,
        bus: LiveBus,
        settings_store: SettingsStore,
        guard: DuplicateGuard,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._source = source
        self._recorder = recorder
        self._bus = bus
        self._settings_store = settings_store
        self._guard = guard
        self._clock = clock
        self._seen_scales: dict[str, SeenScale] = {}
        self._session: asyncio.Task[None] | None = None

    @property
    def source_name(self) -> str:
        return self._source.name

    @property
    def is_scanning(self) -> bool:
        return self._session is not None and not self._session.done()

    def seen_scales(self) -> list[SeenScale]:
        return sorted(self._seen_scales.values(), key=lambda scale: scale.last_seen_at, reverse=True)

    def start_session(self, timeout_seconds: float = DEFAULT_SESSION_SECONDS) -> None:
        if self.is_scanning:
            return
        self._session = asyncio.create_task(self._run_session(timeout_seconds), name="scale-session")

    async def stop_session(self) -> None:
        if not self.is_scanning or self._session is None:
            return
        self._session.cancel()
        try:
            await self._session
        except asyncio.CancelledError:
            pass

    async def _run_session(self, timeout_seconds: float) -> None:
        self._publish_scan(ScanState.SCANNING)
        try:
            async with asyncio.timeout(timeout_seconds):
                async with aclosing(self._source.advertisements()) as advertisements:
                    async for advertisement in advertisements:
                        if self.handle(advertisement) is not None:
                            self._publish_scan(ScanState.DONE)
                            return
            self._publish_scan(ScanState.ERROR, "Tartı kaynağı beklenmedik şekilde kapandı")
        except TimeoutError:
            self._publish_scan(ScanState.TIMEOUT, "Süre doldu, kesin ölçüm alınamadı")
        except asyncio.CancelledError:
            self._publish_scan(ScanState.CANCELLED)
            raise
        except Exception as error:  # noqa: BLE001 - adaptör hataları platforma göre değişir; kullanıcıya gösterilir
            logger.exception("Tartı taraması başarısız")
            self._publish_scan(ScanState.ERROR, str(error) or type(error).__name__)

    def handle(self, advertisement: Advertisement) -> RecordedMeasurement | None:
        """Paketi işler; yeni bir kesin ölçüm kaydedildiyse onu döner."""
        try:
            packet = parse_packet(advertisement.raw)
        except PacketError as error:
            logger.debug("Paket atlandı: %s", error)
            return None
        now = self._clock().replace(microsecond=0)
        settings = self._settings_store.get()
        is_accepted = settings.accepts_mac(packet.mac)
        self._seen_scales[packet.mac] = SeenScale(packet.mac, now, advertisement.rssi, not is_accepted)
        if not is_accepted:
            return None
        self._bus.publish("reading", _reading_payload(packet, advertisement.rssi, now))
        if not (packet.is_locked and self._guard.register(packet.mac, packet.sequence_no, now)):
            return None
        recorded = self._recorder.record(packet, now)
        logger.info("Ölçüm kaydedildi (id=%s)", recorded.measurement_id)
        self._bus.publish("measurement_saved", asdict(recorded))
        return recorded

    def _publish_scan(self, state: ScanState, message: str = "") -> None:
        self._bus.publish(
            "scan_status",
            {"source": self._source.name, "state": state.value, "message": message, "at": self._clock()},
        )


def _reading_payload(packet: ScalePacket, rssi: int | None, received_at: datetime) -> dict:
    return {
        "mac": packet.mac,
        "sequence_no": packet.sequence_no,
        "is_locked": packet.is_locked,
        "is_fat_scale": packet.is_fat_scale,
        "display": packet.weight.display(),
        "value": packet.weight.value,
        "unit": packet.weight.unit.value,
        "weight_kg": round(packet.weight.to_kg(), 2),
        "resistance_ohm": packet.resistance_ohm,
        "rssi": rssi,
        "received_at": received_at,
    }
