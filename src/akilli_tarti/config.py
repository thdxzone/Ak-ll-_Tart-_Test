from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class ScaleSourceKind(StrEnum):
    FAKE = "fake"
    BLE = "ble"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./akilli_tarti.db"
    scale_source: ScaleSourceKind = ScaleSourceKind.FAKE
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"
    dedup_window_minutes: int = 10
    body_composition_calculator: str = "sun2003"
    ble_scanning_mode: Literal["active", "passive"] = "passive"
    fake_measurement_interval_seconds: float = 25.0
    fake_scale_mac: str = "C8:47:8C:12:34:56"


@lru_cache
def get_settings() -> Settings:
    return Settings()
