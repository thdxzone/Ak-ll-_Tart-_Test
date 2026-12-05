from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Column,
    Enum,
    ForeignKey,
    Index,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from akilli_tarti.domain.enums import Gender, GoalDirection
from akilli_tarti.domain.units import WeightUnit

MANUAL_SCALE_MAC = "MANUAL"


class Base(DeclarativeBase):
    pass


def _enum_column(enum_type: type) -> Enum:
    return Enum(
        enum_type,
        native_enum=False,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


measurement_tags = Table(
    "measurement_tags",
    Base.metadata,
    Column("measurement_id", ForeignKey("measurements.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(60))
    login_name: Mapped[str] = mapped_column(String(60), unique=True)
    pin_hash: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (UniqueConstraint("account_id", "nickname", name="uq_profiles_account_nickname"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    nickname: Mapped[str] = mapped_column(String(50))
    full_name: Mapped[str] = mapped_column(String(120))
    gender: Mapped[Gender | None] = mapped_column(_enum_column(Gender))
    birth_date: Mapped[date]
    height_cm: Mapped[float | None]
    color: Mapped[str] = mapped_column(String(7))
    icon: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    goal: Mapped["Goal | None"] = relationship(
        back_populates="profile", cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )

    def age_on(self, day: date) -> int:
        had_birthday = (day.month, day.day) >= (self.birth_date.month, self.birth_date.day)
        return day.year - self.birth_date.year - (0 if had_birthday else 1)


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), unique=True
    )
    direction: Mapped[GoalDirection] = mapped_column(_enum_column(GoalDirection))
    target_kg: Mapped[float]
    target_date: Mapped[date | None]
    start_kg: Mapped[float | None]
    start_date: Mapped[date]

    profile: Mapped[Profile] = relationship(back_populates="goal")


class ScalePairing(Base):
    """Hesabın eşleştirdiği tartı; telefondan gelen ölçümler yalnızca eşleşmiş tartılardan kabul edilir."""

    __tablename__ = "scale_pairings"
    __table_args__ = (UniqueConstraint("account_id", "scale_mac", name="uq_scale_pairings_account_mac"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    scale_mac: Mapped[str] = mapped_column(String(17))
    name: Mapped[str] = mapped_column(String(40))
    paired_at: Mapped[datetime] = mapped_column(default=datetime.now)


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)


class Measurement(Base):
    __tablename__ = "measurements"
    __table_args__ = (
        Index("ix_measurements_profile_time", "profile_id", "measured_at"),
        Index("ix_measurements_scale_sequence", "scale_mac", "sequence_no", "measured_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="SET NULL")
    )
    scale_mac: Mapped[str] = mapped_column(String(17))
    sequence_no: Mapped[int]
    weight_kg: Mapped[float]
    original_value: Mapped[float]
    original_unit: Mapped[WeightUnit] = mapped_column(_enum_column(WeightUnit))
    resistance_ohm: Mapped[int]
    is_fat_scale: Mapped[bool]
    measured_at: Mapped[datetime] = mapped_column(index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    is_verified: Mapped[bool] = mapped_column(default=False)

    tags: Mapped[list[Tag]] = relationship(secondary=measurement_tags, lazy="selectin")


class SettingEntry(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
