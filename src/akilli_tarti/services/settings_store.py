import re
import threading
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session, sessionmaker

from akilli_tarti.domain.units import KG_PER_LB
from akilli_tarti.repositories.settings_repo import SettingsRepository

_MAC_PATTERN = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
_SERVER_KEY = "server"

DISPLAY_UNIT_KG_FACTORS: dict[str, float] = {"kg": 1.0, "lb": KG_PER_LB}


class ServerSettings(BaseModel):
    """Tüm hesaplar için ortak: hangi tartının dinleneceği."""

    mac_filter: list[str] = Field(default_factory=list)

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


class AccountSettings(BaseModel):
    """Hesaba özel tercihler."""

    display_unit: Literal["kg", "lb"] = "kg"
    active_profile_id: int | None = None
    match_tolerance_kg: float = Field(default=3.0, gt=0, le=20)
    goal_maintain_tolerance_kg: float = Field(default=1.0, gt=0, le=10)
    alert_parameters: dict[str, dict[str, float]] = Field(default_factory=dict)
    disabled_alert_rules: list[str] = Field(default_factory=list)


SERVER_FIELDS = frozenset(ServerSettings.model_fields)
ACCOUNT_FIELDS = frozenset(AccountSettings.model_fields)

SettingsModel = TypeVar("SettingsModel", ServerSettings, AccountSettings)


class SettingsStore:
    """Ayarları DB'de tutar; her pakette DB'ye gitmemek için bellekte önbellekler."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._lock = threading.Lock()
        self._cache: dict[str, BaseModel] = {}

    def server(self) -> ServerSettings:
        return self._load(_SERVER_KEY, ServerSettings)

    def account(self, account_id: int) -> AccountSettings:
        return self._load(_account_key(account_id), AccountSettings)

    def update_server(self, changes: dict[str, Any]) -> ServerSettings:
        return self._save(_SERVER_KEY, ServerSettings, changes)

    def update_account(self, account_id: int, changes: dict[str, Any]) -> AccountSettings:
        return self._save(_account_key(account_id), AccountSettings, changes)

    def _load(self, key: str, model: type[SettingsModel]) -> SettingsModel:
        cached = self._cache.get(key)
        if cached is None:
            with self._session_factory() as session:
                stored = SettingsRepository(session).get(key)
            cached = model.model_validate(stored or {})
            self._cache[key] = cached
        return cached  # type: ignore[return-value]

    def _save(self, key: str, model: type[SettingsModel], changes: dict[str, Any]) -> SettingsModel:
        with self._lock:
            updated = model.model_validate({**self._load(key, model).model_dump(), **changes})
            with self._session_factory.begin() as session:
                SettingsRepository(session).put(key, updated.model_dump(mode="json"))
            self._cache[key] = updated
            return updated


def _account_key(account_id: int) -> str:
    return f"account:{account_id}"
