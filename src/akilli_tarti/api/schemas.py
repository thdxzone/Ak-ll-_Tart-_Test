from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from akilli_tarti.domain.enums import Gender, GoalDirection


class ProfileIn(BaseModel):
    nickname: str = Field(min_length=1, max_length=50)
    full_name: str = Field(min_length=1, max_length=120)
    gender: Gender | None = None
    birth_date: date
    height_cm: float | None = Field(default=None, ge=50, le=250)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    icon: str = Field(min_length=1, max_length=16)

    @field_validator("nickname", "full_name")
    @classmethod
    def _strip(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Boş bırakılamaz")
        return stripped

    @field_validator("birth_date")
    @classmethod
    def _not_in_future(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("Doğum tarihi gelecekte olamaz")
        return value


class GoalIn(BaseModel):
    direction: GoalDirection
    target_kg: float = Field(ge=20, le=350)
    target_date: date | None = None


class MeasurementPatch(BaseModel):
    profile_id: int | None = None
    note: str | None = Field(default=None, max_length=1000)
    tags: list[str] | None = None
    is_verified: bool | None = None

    @field_validator("tags")
    @classmethod
    def _limit_tag_length(cls, tags: list[str] | None) -> list[str] | None:
        if tags and any(len(tag.strip()) > 40 for tag in tags):
            raise ValueError("Etiket en fazla 40 karakter olabilir")
        return tags


class ActiveProfileIn(BaseModel):
    profile_id: int | None


class SettingsPatch(BaseModel):
    mac_filter: list[str] | None = None
    display_unit: Literal["kg", "lb"] | None = None
    match_tolerance_kg: float | None = None
    goal_maintain_tolerance_kg: float | None = None
    alert_parameters: dict[str, dict[str, float]] | None = None
    disabled_alert_rules: list[str] | None = None
