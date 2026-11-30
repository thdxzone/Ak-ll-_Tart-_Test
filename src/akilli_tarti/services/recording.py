from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from akilli_tarti.domain.matching import ProfileWeight, match_measurement
from akilli_tarti.domain.models import Measurement, Profile
from akilli_tarti.repositories.measurement_repo import MeasurementRepository
from akilli_tarti.repositories.profile_repo import ProfileRepository
from akilli_tarti.scale.packet import ScalePacket
from akilli_tarti.services.settings_store import SettingsStore


@dataclass(frozen=True)
class ProfileRef:
    id: int
    nickname: str
    color: str
    icon: str


@dataclass(frozen=True)
class RecordedMeasurement:
    measurement_id: int
    weight_kg: float
    measured_at: datetime
    assigned_profile: ProfileRef | None
    suggested_profile: ProfileRef | None


class MeasurementRecorder:
    def __init__(self, session_factory: sessionmaker[Session], settings_store: SettingsStore) -> None:
        self._session_factory = session_factory
        self._settings_store = settings_store

    def record(self, packet: ScalePacket, measured_at: datetime, account_id: int) -> RecordedMeasurement:
        settings = self._settings_store.account(account_id)
        weight_kg = round(packet.weight.to_kg(), 2)
        with self._session_factory.begin() as session:
            profiles = ProfileRepository(session, account_id)
            measurements = MeasurementRepository(session, account_id)
            active = profiles.get(settings.active_profile_id) if settings.active_profile_id else None
            latest_weights = [
                ProfileWeight(profile_id, measurement.weight_kg)
                for profile_id, measurement in measurements.latest_by_profile().items()
            ]
            match = match_measurement(
                weight_kg, active.id if active else None, latest_weights, settings.match_tolerance_kg
            )
            measurement = measurements.add(
                Measurement(
                    profile_id=match.assigned_profile_id,
                    scale_mac=packet.mac,
                    sequence_no=packet.sequence_no,
                    weight_kg=weight_kg,
                    original_value=packet.weight.value,
                    original_unit=packet.weight.unit,
                    resistance_ohm=packet.resistance_ohm,
                    is_fat_scale=packet.is_fat_scale,
                    measured_at=measured_at,
                )
            )
            suggested = profiles.get(match.suggested_profile_id) if match.suggested_profile_id else None
            return RecordedMeasurement(
                measurement_id=measurement.id,
                weight_kg=weight_kg,
                measured_at=measured_at,
                assigned_profile=_to_ref(active),
                suggested_profile=_to_ref(suggested),
            )


def _to_ref(profile: Profile | None) -> ProfileRef | None:
    if profile is None:
        return None
    return ProfileRef(profile.id, profile.nickname, profile.color, profile.icon)
