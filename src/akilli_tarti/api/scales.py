from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, field_validator

from akilli_tarti.api.deps import AccountDep, ContainerDep, SessionDep
from akilli_tarti.domain.models import ScalePairing
from akilli_tarti.repositories.scale_pairing_repo import ScalePairingRepository
from akilli_tarti.scale.packet import PacketError, parse_packet
from akilli_tarti.services.recording import RecordedMeasurement
from akilli_tarti.services.settings_store import normalize_mac

router = APIRouter(prefix="/api/scales", tags=["tartılar"])

MAX_CLOCK_SKEW = timedelta(minutes=5)
DEFAULT_SCALE_NAME = "Tartım"


@dataclass(frozen=True)
class PairedScaleView:
    mac: str
    name: str
    paired_at: datetime


class PairIn(BaseModel):
    mac: str
    name: str = Field(default=DEFAULT_SCALE_NAME, min_length=1, max_length=40)

    @field_validator("mac")
    @classmethod
    def _normalize_mac(cls, mac: str) -> str:
        return normalize_mac(mac)


class PhoneReadingIn(BaseModel):
    raw_hex: str = Field(pattern=r"^[0-9a-fA-F]{30}$", description="Tartının 15 baytlık yayın paketi")
    measured_at: datetime | None = Field(default=None, description="Telefonun ölçüm zamanı; boşsa sunucu saati")


@dataclass(frozen=True)
class PhoneReadingResult:
    duplicate: bool
    measurement: RecordedMeasurement | None


@router.get("/paired")
def list_paired(session: SessionDep, account: AccountDep) -> list[PairedScaleView]:
    return [_view(p) for p in ScalePairingRepository(session, account.id).list_all()]


@router.post("/paired", status_code=201)
def pair_scale(payload: PairIn, session: SessionDep, account: AccountDep) -> PairedScaleView:
    repo = ScalePairingRepository(session, account.id)
    pairing = repo.get(payload.mac)
    if pairing is None:
        pairing = repo.add(payload.mac, payload.name)
    else:
        pairing.name = payload.name
    session.commit()
    return _view(pairing)


@router.delete("/paired/{mac}", status_code=204)
def unpair_scale(mac: str, session: SessionDep, account: AccountDep) -> Response:
    repo = ScalePairingRepository(session, account.id)
    try:
        pairing = repo.get(normalize_mac(mac))
    except ValueError:
        pairing = None
    if pairing is None:
        raise HTTPException(404, "Bu tartı hesabınıza eşleştirilmemiş")
    repo.delete(pairing)
    session.commit()
    return Response(status_code=204)


@router.post("/readings")
def submit_phone_reading(
    payload: PhoneReadingIn, session: SessionDep, account: AccountDep, container: ContainerDep
) -> PhoneReadingResult:
    """Mobil uygulama, telefonun Bluetooth'uyla okuduğu kesin ölçüm paketini gönderir."""
    try:
        packet = parse_packet(bytes.fromhex(payload.raw_hex))
    except PacketError as error:
        raise HTTPException(422, f"Geçersiz tartı paketi: {error}") from None
    if not packet.is_locked:
        raise HTTPException(422, "Ölçüm henüz kesinleşmemiş")
    if ScalePairingRepository(session, account.id).get(packet.mac) is None:
        raise HTTPException(403, "Bu tartı hesabınıza eşleştirilmemiş. Önce 'Tartı ekle' ile eşleştirin.")
    measured_at = _local_time(payload.measured_at)
    recorded = container.ingest.record_from_phone(packet, measured_at, account.id)
    return PhoneReadingResult(duplicate=recorded is None, measurement=recorded)


def _local_time(measured_at: datetime | None) -> datetime:
    now = datetime.now()
    if measured_at is None:
        return now
    local = measured_at.astimezone().replace(tzinfo=None) if measured_at.tzinfo else measured_at
    if local > now + MAX_CLOCK_SKEW:
        raise HTTPException(422, "Ölçüm zamanı ileri bir tarih olamaz; telefonun saatini kontrol edin")
    return local


def _view(pairing: ScalePairing) -> PairedScaleView:
    return PairedScaleView(pairing.scale_mac, pairing.name, pairing.paired_at)
