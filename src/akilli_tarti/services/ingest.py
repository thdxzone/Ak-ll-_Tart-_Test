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


class ScannerBusyError(RuntimeError):
    """Tartı şu an başka bir hesabın oturumunda."""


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
        self._session_account_id: int | None = None

    @property
    def source_name(self) -> str:
        return self._source.name

    @property
    def is_scanning(self) -> bool:
        return self._session is not None and not self._session.done()

    def seen_scales(self) -> list[SeenScale]:
        return sorted(self._seen_scales.values(), key=lambda scale: scale.last_seen_at, reverse=True)

    def start_session(self, account_id: int, timeout_seconds: float = DEFAULT_SESSION_SECONDS) -> None:
        if self.is_scanning:
            if self._session_account_id == account_id:
                return
            raise ScannerBusyError("Tartı şu an başka biri tarafından kullanılıyor. Birazdan tekrar deneyin.")
        self._session_account_id = account_id
        self._session = asyncio.create_task(
            self._run_session(account_id, timeout_seconds), name=f"scale-session-{account_id}"
        )

    async def stop_session(self, account_id: int | None = None) -> None:
        """Oturumu durdurur; `account_id` verilirse yalnızca o hesabın oturumunu."""
        if not self.is_scanning or self._session is None:
            return
        if account_id is not None and account_id != self._session_account_id:
            return
        self._session.cancel()
        try:
            await self._session
        except asyncio.CancelledError:
            pass

    async def _run_session(self, account_id: int, timeout_seconds: float) -> None:
        logger.info("Tartı oturumu başladı (hesap=%s, kaynak=%s)", account_id, self._source.name)
        self._publish_scan(account_id, ScanState.SCANNING)
        try:
            async with asyncio.timeout(timeout_seconds):
                async with aclosing(self._source.advertisements()) as advertisements:
                    async for advertisement in advertisements:
                        if self.handle(advertisement, account_id) is not None:
                            self._publish_scan(account_id, ScanState.DONE)
                            return
            self._publish_scan(account_id, ScanState.ERROR, "Tartı kaynağı beklenmedik şekilde kapandı")
        except TimeoutError:
            self._publish_scan(account_id, ScanState.TIMEOUT, "Süre doldu, kesin ölçüm alınamadı")
        except asyncio.CancelledError:
            self._publish_scan(account_id, ScanState.CANCELLED)
            raise
        except Exception as error:  # noqa: BLE001 - adaptör hataları platforma göre değişir; kullanıcıya gösterilir
            logger.exception("Tartı taraması başarısız")
            self._publish_scan(account_id, ScanState.ERROR, str(error) or type(error).__name__)
        finally:
            logger.info("Tartı oturumu bitti (hesap=%s)", account_id)
            self._session_account_id = None

    def handle(self, advertisement: Advertisement, account_id: int) -> RecordedMeasurement | None:
        """Paketi işler; yeni bir kesin ölçüm kaydedildiyse onu döner."""
        try:
            packet = parse_packet(advertisement.raw)
        except PacketError as error:
            logger.debug("Paket atlandı: %s", error)
            return None
        now = self._clock().replace(microsecond=0)
        is_accepted = self._settings_store.server().accepts_mac(packet.mac)
        self._seen_scales[packet.mac] = SeenScale(packet.mac, now, advertisement.rssi, not is_accepted)
        if not is_accepted:
            return None
        self._bus.publish(account_id, "reading", _reading_payload(packet, advertisement.rssi, now))
        if not (packet.is_locked and self._guard.register(packet.mac, packet.sequence_no, now)):
            return None
        recorded = self._recorder.record(packet, now, account_id)
        logger.info("Ölçüm kaydedildi (id=%s)", recorded.measurement_id)
        self._bus.publish(account_id, "measurement_saved", asdict(recorded))
        return recorded

    def record_from_phone(
        self, packet: ScalePacket, measured_at: datetime, account_id: int
    ) -> RecordedMeasurement | None:
        """Telefonun kendi Bluetooth'uyla okuduğu kesin ölçümü kaydeder; tekrar paketse None döner."""
        measured_at = measured_at.replace(microsecond=0)
        if not self._guard.register(packet.mac, packet.sequence_no, measured_at):
            return None
        recorded = self._recorder.record(packet, measured_at, account_id)
        logger.info("Telefondan ölçüm kaydedildi (id=%s)", recorded.measurement_id)
        self._bus.publish(account_id, "measurement_saved", asdict(recorded))
        return recorded

    def _publish_scan(self, account_id: int, state: ScanState, message: str = "") -> None:
        self._bus.publish(
            account_id,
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
