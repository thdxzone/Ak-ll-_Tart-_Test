from typing import Any

from sqlalchemy.orm import Session

from akilli_tarti.domain.models import SettingEntry


class SettingsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, key: str) -> dict[str, Any] | None:
        entry = self._session.get(SettingEntry, key)
        return entry.value if entry else None

    def put(self, key: str, value: dict[str, Any]) -> None:
        entry = self._session.get(SettingEntry, key)
        if entry is None:
            self._session.add(SettingEntry(key=key, value=value))
        else:
            entry.value = value
