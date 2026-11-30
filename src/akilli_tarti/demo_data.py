"""Sentetik örnek veriyle bir hesap oluşturur (gerçek kişi verisi değildir).

Örnek:
    python -m akilli_tarti.demo_data --name Deneme --pin 1234 --gender male \
        --birth-date 2003-01-01 --height 170 --current-kg 68 --weeks 8
"""

import argparse
import random
from datetime import date, datetime, time, timedelta

from akilli_tarti.config import get_settings
from akilli_tarti.db import create_db_engine, create_session_factory, init_schema
from akilli_tarti.domain.enums import Gender
from akilli_tarti.domain.models import Measurement
from akilli_tarti.domain.units import WeightUnit
from akilli_tarti.repositories.measurement_repo import MeasurementRepository
from akilli_tarti.repositories.tag_repo import TagRepository
from akilli_tarti.services.accounts import Registration, register_account
from akilli_tarti.services.settings_store import SettingsStore

WEEKLY_LOSS_KG = 0.3
SKIP_DAY_PROBABILITY = 0.2
MORNING_TAG = "sabah aç karnına"
DEMO_SCALE_MAC = "C8:47:8C:DE:00:01"


def main() -> None:
    args = _parse_args()
    engine = create_db_engine(get_settings().database_url)
    init_schema(engine)
    session_factory = create_session_factory(engine)
    rng = random.Random(args.seed)

    with session_factory.begin() as session:
        registration = Registration(
            name=args.name,
            pin=args.pin,
            birth_date=args.birth_date,
            weight_kg=args.current_kg,
            height_cm=args.height,
            gender=Gender(args.gender),
        )
        registered = register_account(session, registration, datetime.now() - timedelta(minutes=5))
        account_id, profile_id = registered.account.id, registered.profile.id
        morning_tag = TagRepository(session).get_or_create([MORNING_TAG])[0]
        repo = MeasurementRepository(session, account_id)
        history = _generate_history(profile_id, args, rng)
        for measurement in history:
            if measurement.measured_at.hour < 10:
                measurement.tags = [morning_tag]
            repo.add(measurement)

    SettingsStore(session_factory).update_account(account_id, {"active_profile_id": profile_id})
    print(f"Hesap '{args.name}' oluşturuldu: {len(history) + 1} sentetik ölçüm (giriş PIN'i: --pin)")


def _generate_history(profile_id: int, args: argparse.Namespace, rng: random.Random) -> list[Measurement]:
    today = date.today()
    days = args.weeks * 7
    start_kg = args.current_kg + WEEKLY_LOSS_KG * args.weeks
    measurements: list[Measurement] = []
    for offset in range(days, 1, -1):
        if rng.random() < SKIP_DAY_PROBABILITY:
            continue
        day = today - timedelta(days=offset - 1)
        progress = (days - offset) / max(days - 1, 1)
        weekend_bump = 0.3 if day.weekday() >= 5 else 0.0
        weight = round(start_kg - (start_kg - args.current_kg) * progress + weekend_bump + rng.gauss(0, 0.25), 1)
        measurements.append(
            Measurement(
                profile_id=profile_id,
                scale_mac=DEMO_SCALE_MAC,
                sequence_no=len(measurements) % 256,
                weight_kg=weight,
                original_value=weight,
                original_unit=WeightUnit.KG,
                resistance_ohm=rng.randint(470, 520),
                is_fat_scale=True,
                measured_at=datetime.combine(day, _measurement_time(rng)),
                note="",
                is_verified=False,
            )
        )
    return measurements


def _measurement_time(rng: random.Random) -> time:
    if rng.random() < 0.85:
        return time(7, rng.randint(0, 59))
    return time(20, rng.randint(0, 59))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sentetik örnek tartı verisiyle hesap oluşturur")
    parser.add_argument("--name", required=True)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--gender", choices=[g.value for g in Gender], required=True)
    parser.add_argument("--birth-date", type=date.fromisoformat, required=True)
    parser.add_argument("--height", type=float, required=True)
    parser.add_argument("--current-kg", type=float, required=True)
    parser.add_argument("--weeks", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


if __name__ == "__main__":
    main()
