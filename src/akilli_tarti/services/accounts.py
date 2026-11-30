from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy.orm import Session

from akilli_tarti.domain.enums import Gender
from akilli_tarti.domain.models import MANUAL_SCALE_MAC, Account, Measurement, Profile
from akilli_tarti.domain.units import WeightUnit
from akilli_tarti.repositories.account_repo import AccountRepository
from akilli_tarti.repositories.measurement_repo import MeasurementRepository
from akilli_tarti.repositories.profile_repo import ProfileRepository
from akilli_tarti.services.auth import hash_pin, normalize_login_name

DEFAULT_PROFILE_COLOR = "#127a66"
DEFAULT_PROFILE_ICON = "👤"
SIGNUP_WEIGHT_NOTE = "Kayıt sırasında girilen kilo"


class LoginNameTakenError(ValueError):
    pass


@dataclass(frozen=True)
class Registration:
    name: str
    pin: str
    birth_date: date
    weight_kg: float
    height_cm: float | None = None
    gender: Gender | None = None


@dataclass(frozen=True)
class RegisteredAccount:
    account: Account
    profile: Profile


def register_account(session: Session, registration: Registration, now: datetime) -> RegisteredAccount:
    """Hesabı, ilk profili ve kayıtta girilen kiloyu ilk ölçüm olarak oluşturur."""
    login_name = normalize_login_name(registration.name)
    accounts = AccountRepository(session)
    if accounts.get_by_login_name(login_name) is not None:
        raise LoginNameTakenError(login_name)
    account = accounts.add(
        Account(display_name=registration.name, login_name=login_name, pin_hash=hash_pin(registration.pin))
    )
    profile = ProfileRepository(session, account.id).add(
        Profile(
            nickname=registration.name[:50],
            full_name=registration.name,
            gender=registration.gender,
            birth_date=registration.birth_date,
            height_cm=registration.height_cm,
            color=DEFAULT_PROFILE_COLOR,
            icon=DEFAULT_PROFILE_ICON,
        )
    )
    MeasurementRepository(session, account.id).add(
        Measurement(
            profile_id=profile.id,
            scale_mac=MANUAL_SCALE_MAC,
            sequence_no=0,
            weight_kg=round(registration.weight_kg, 2),
            original_value=registration.weight_kg,
            original_unit=WeightUnit.KG,
            resistance_ohm=0,
            is_fat_scale=False,
            measured_at=now.replace(microsecond=0),
            note=SIGNUP_WEIGHT_NOTE,
        )
    )
    return RegisteredAccount(account, profile)
