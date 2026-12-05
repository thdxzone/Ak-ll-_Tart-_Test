import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from akilli_tarti.config import ScaleSourceKind, Settings
from akilli_tarti.db import create_db_engine, create_session_factory, init_schema
from akilli_tarti.domain.alerts import AlertRule, load_rules
from akilli_tarti.domain.body_composition import BodyCompositionCalculator, get_calculator
from akilli_tarti.domain.dedup import DuplicateGuard
from akilli_tarti.repositories.measurement_repo import recent_packet_keys
from akilli_tarti.scale.fake_source import FakeScaleSource
from akilli_tarti.scale.remote_source import RemoteScaleSource
from akilli_tarti.scale.source import ScaleSource
from akilli_tarti.services.auth import LoginThrottle
from akilli_tarti.services.ingest import MeasurementIngestService
from akilli_tarti.services.live_bus import LiveBus
from akilli_tarti.services.recording import MeasurementRecorder
from akilli_tarti.services.settings_store import SettingsStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AppContainer:
    config: Settings
    session_factory: sessionmaker[Session]
    settings_store: SettingsStore
    bus: LiveBus
    calculator: BodyCompositionCalculator
    alert_rules: list[AlertRule]
    ingest: MeasurementIngestService
    login_throttle: LoginThrottle
    remote_source: RemoteScaleSource | None
    secret_key: str

    @property
    def token_max_age_seconds(self) -> int:
        return self.config.session_max_age_days * 24 * 3600


def build_container(config: Settings, source: ScaleSource | None = None) -> AppContainer:
    engine = create_db_engine(config.database_url)
    init_schema(engine)
    session_factory = create_session_factory(engine)
    settings_store = SettingsStore(session_factory)
    bus = LiveBus()
    source = source or create_scale_source(config)
    ingest = MeasurementIngestService(
        source=source,
        recorder=MeasurementRecorder(session_factory, settings_store),
        bus=bus,
        settings_store=settings_store,
        guard=_seeded_guard(session_factory, timedelta(minutes=config.dedup_window_minutes)),
    )
    return AppContainer(
        config=config,
        session_factory=session_factory,
        settings_store=settings_store,
        bus=bus,
        calculator=get_calculator(config.body_composition_calculator),
        alert_rules=load_rules(),
        ingest=ingest,
        login_throttle=LoginThrottle(),
        remote_source=source if isinstance(source, RemoteScaleSource) else None,
        secret_key=_resolve_secret(config),
    )


def create_scale_source(config: Settings) -> ScaleSource:
    if config.scale_source is ScaleSourceKind.BLE:
        from akilli_tarti.scale.ble_source import BleScaleSource

        return BleScaleSource(config.ble_scanning_mode)
    if config.scale_source is ScaleSourceKind.REMOTE:
        return RemoteScaleSource()
    return FakeScaleSource(config.fake_scale_mac, config.fake_measurement_interval_seconds)


def _resolve_secret(config: Settings) -> str:
    if config.secret_key:
        return config.secret_key
    logger.warning("SECRET_KEY tanımlı değil; geçici anahtar üretildi, yeniden başlatınca oturumlar kapanır")
    return secrets.token_urlsafe(32)


def _seeded_guard(session_factory: sessionmaker[Session], window: timedelta) -> DuplicateGuard:
    guard = DuplicateGuard(window)
    with session_factory() as session:
        guard.seed(recent_packet_keys(session, datetime.now() - window))
    return guard
