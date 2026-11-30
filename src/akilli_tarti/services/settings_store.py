import re
import threading
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session, sessionmaker

from akilli_tarti.domain.units import KG_PER_LB
from akilli_tarti.repositories.settings_repo import SettingsRepository

_MAC_PATTERN = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
_SETTINGS_KEY = "app"

DISPLAY_UNIT_KG_FACTORS: dict[str, float] = {"kg": 1.0, "lb": KG_PER_LB}


class AppSettings(BaseModel):
    mac_filter: list[str] = Field(default_factory=list)
    display_unit: Literal["kg", "lb"] = "kg"
    active_profile_id: int | None = None
    match_tolerance_kg: float = Field(default=3.0, gt=0, le=20)
    goal_maintain_tolerance_kg: float = Field(default=1.0, gt=0, le=10)
    alert_parameters: dict[str, dict[str, float]] = Field(default_factory=dict)
    disabled_alert_rules: list[str] = Field(default_factory=list)

    @field_validator("mac_filter")
    @classmethod
    def _normalize_macs(cls, macs: list[str]) -> list[str]:
        normalized = [mac.strip().upper().replace("-", ":") for mac in macs if mac.strip()]
        invalid = [mac for mac in normalized if not _MAC_PATTERN.match(mac)]
        if invalid:
            raise ValueError(f"Geçersiz MAC adresi: {', '.join(invalid)}")
        return list(dict.fromkeys(normalized))

    def accepts_mac(self, mac: str) -> bool:
        return not self.mac_filter or mac in self.mac_filter


class SettingsStore:
    """Ayarları DB'de tutar; her pakette DB'ye gitmemek için bellekte önbellekler."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._lock = threading.Lock()
        self._cached: AppSettings | None = None

    def get(self) -> AppSettings:
        if self._cached is None:
            with self._session_factory() as session:
                stored = SettingsRepository(session).get(_SETTINGS_KEY)
            self._cached = AppSettings.model_validate(stored or {})
        return self._cached

    def update(self, changes: dict[str, Any]) -> AppSettings:
        with self._lock:
            updated = AppSettings.model_validate({**self.get().model_dump(), **changes})
            with self._session_factory.begin() as session:
                SettingsRepository(session).put(_SETTINGS_KEY, updated.model_dump(mode="json"))
            self._cached = updated
            return updated
