from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_POSTGRES_PREFIXES = ("postgres://", "postgresql://")


class ScaleSourceKind(StrEnum):
    FAKE = "fake"
    BLE = "ble"
    REMOTE = "remote"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./akilli_tarti.db"
    scale_source: ScaleSourceKind = ScaleSourceKind.FAKE
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"
    secret_key: str | None = None
    session_cookie_secure: bool = False
    gateway_token: str | None = None
    session_max_age_days: int = 30
    dedup_window_minutes: int = 10
    scan_session_seconds: int = 90
    body_composition_calculator: str = "sun2003"
    ble_scanning_mode: Literal["active", "passive"] = "passive"
    fake_measurement_interval_seconds: float = 25.0
    fake_scale_mac: str = "C8:47:8C:12:34:56"

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, url: str) -> str:
        """Coolify/Heroku tarzı `postgres://` adreslerini SQLAlchemy + psycopg biçimine çevirir."""
        for prefix in _POSTGRES_PREFIXES:
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
