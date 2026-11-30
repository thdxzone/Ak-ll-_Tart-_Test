"""Sentetik örnek veri yükler (gerçek kişi verisi değildir).

Örnek:
    python -m akilli_tarti.demo_data --nickname Ben --gender male --birth-date 2003-01-01 \
        --height 170 --current-kg 68 --weeks 8
"""

import argparse
import random
from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from akilli_tarti.config import get_settings
from akilli_tarti.db import create_db_engine, create_session_factory, init_schema
from akilli_tarti.domain.enums import Gender
from akilli_tarti.domain.models import Measurement, Profile
from akilli_tarti.domain.units import WeightUnit
from akilli_tarti.repositories.tag_repo import TagRepository
from akilli_tarti.services.settings_store import SettingsStore

WEEKLY_LOSS_KG = 0.3
SKIP_DAY_PROBABILITY = 0.2
MORNING_TAG = "sabah aç karnına"


def main() -> None:
    args = _parse_args()
    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    init_schema(engine)
    session_factory = create_session_factory(engine)
    rng = random.Random(args.seed)

    with session_factory.begin() as session:
        profile = session.scalar(select(Profile).where(Profile.nickname == args.nickname))
        if profile is None:
            profile = Profile(
                nickname=args.nickname,
                full_name=args.nickname,
                gender=Gender(args.gender),
                birth_date=args.birth_date,
                height_cm=args.height,
                color="#2f6fe4",
                icon="👤",
            )
            session.add(profile)
            session.flush()
        morning_tag = TagRepository(session).get_or_create([MORNING_TAG])[0]
        measurements = _generate(profile.id, args, rng)
        for measurement in measurements:
            if measurement.measured_at.hour < 10:
                measurement.tags = [morning_tag]
        session.add_all(measurements)
        profile_id = profile.id

    SettingsStore(session_factory).update({"active_profile_id": profile_id})
    print(f"{len(measurements)} örnek ölçüm yüklendi → profil '{args.nickname}' (id={profile_id}, aktif)")


def _generate(profile_id: int, args: argparse.Namespace, rng: random.Random) -> list[Measurement]:
    today = date.today()
    days = args.weeks * 7
    start_kg = args.current_kg + WEEKLY_LOSS_KG * args.weeks
    measurements: list[Measurement] = []
    for offset in range(days, 0, -1):
        day = today - timedelta(days=offset - 1)
        is_last_day = offset == 1
        if not is_last_day and rng.random() < SKIP_DAY_PROBABILITY:
            continue
        progress = (days - offset) / max(days - 1, 1)
        weekend_bump = 0.3 if day.weekday() >= 5 else 0.0
        noise = 0.0 if is_last_day else rng.gauss(0, 0.25)
        weight = round(start_kg - (start_kg - args.current_kg) * progress + weekend_bump + noise, 1)
        measured_at = datetime.combine(day, _measurement_time(rng))
        if is_last_day:
            measured_at = min(measured_at, datetime.now().replace(second=0, microsecond=0) - timedelta(minutes=5))
        measurements.append(
            Measurement(
                profile_id=profile_id,
                scale_mac="C8:47:8C:DE:00:01",
                sequence_no=len(measurements) % 256,
                weight_kg=weight,
                original_value=weight,
                original_unit=WeightUnit.KG,
                resistance_ohm=rng.randint(470, 520),
                is_fat_scale=True,
                measured_at=measured_at,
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
    parser = argparse.ArgumentParser(description="Sentetik örnek tartı verisi yükler")
    parser.add_argument("--nickname", default="Ben")
    parser.add_argument("--gender", choices=[g.value for g in Gender], required=True)
    parser.add_argument("--birth-date", type=date.fromisoformat, required=True)
    parser.add_argument("--height", type=float, required=True)
    parser.add_argument("--current-kg", type=float, required=True)
    parser.add_argument("--weeks", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


if __name__ == "__main__":
    main()
