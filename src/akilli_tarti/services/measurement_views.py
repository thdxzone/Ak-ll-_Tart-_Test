from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from akilli_tarti.domain.analytics.points import WeightPoint
from akilli_tarti.domain.bmi import calculate_bmi, classify_bmi
from akilli_tarti.domain.body_composition import (
    BodyComposition,
    BodyCompositionCalculator,
    BodyMeasurementInput,
)
from akilli_tarti.domain.energy import basal_metabolic_rate
from akilli_tarti.domain.models import Measurement, Profile
from akilli_tarti.domain.units import WeightReading


@dataclass(frozen=True)
class DateRange:
    start: date | None = None
    end: date | None = None

    @property
    def start_at(self) -> datetime | None:
        return datetime.combine(self.start, time.min) if self.start else None

    @property
    def end_before(self) -> datetime | None:
        return datetime.combine(self.end + timedelta(days=1), time.min) if self.end else None

    def contains(self, moment: datetime) -> bool:
        after_start = self.start_at is None or moment >= self.start_at
        before_end = self.end_before is None or moment < self.end_before
        return after_start and before_end


@dataclass(frozen=True)
class MeasurementView:
    id: int
    profile_id: int | None
    measured_at: datetime
    weight_kg: float
    original_display: str
    original_unit: str
    resistance_ohm: int
    scale_mac: str
    bmi: float | None
    bmi_category: str | None
    bmi_label: str | None
    body_fat_percent: float | None
    body_water_percent: float | None
    skeletal_muscle_kg: float | None
    bmr_kcal: int | None
    note: str
    tags: list[str]
    is_verified: bool


def to_point(measurement: Measurement) -> WeightPoint:
    return WeightPoint(
        measured_at=measurement.measured_at,
        weight_kg=measurement.weight_kg,
        measurement_id=measurement.id,
        is_verified=measurement.is_verified,
    )


def to_view(
    measurement: Measurement, profile: Profile | None, calculator: BodyCompositionCalculator
) -> MeasurementView:
    bmi = calculate_bmi(measurement.weight_kg, profile.height_cm) if profile and profile.height_cm else None
    category = classify_bmi(bmi) if bmi is not None else None
    composition = _body_composition(measurement, profile, calculator)
    return MeasurementView(
        id=measurement.id,
        profile_id=measurement.profile_id,
        measured_at=measurement.measured_at,
        weight_kg=measurement.weight_kg,
        original_display=WeightReading(measurement.original_value, measurement.original_unit).display(),
        original_unit=measurement.original_unit.value,
        resistance_ohm=measurement.resistance_ohm,
        scale_mac=measurement.scale_mac,
        bmi=bmi,
        bmi_category=category.value if category else None,
        bmi_label=category.label if category else None,
        body_fat_percent=composition.body_fat_percent if composition else None,
        body_water_percent=composition.body_water_percent if composition else None,
        skeletal_muscle_kg=composition.skeletal_muscle_kg if composition else None,
        bmr_kcal=_bmr(measurement, profile),
        note=measurement.note,
        tags=sorted(tag.name for tag in measurement.tags),
        is_verified=measurement.is_verified,
    )


def _bmr(measurement: Measurement, profile: Profile | None) -> int | None:
    if profile is None or profile.height_cm is None or profile.gender is None:
        return None
    age = profile.age_on(measurement.measured_at.date())
    return basal_metabolic_rate(measurement.weight_kg, profile.height_cm, age, profile.gender)


def _body_composition(
    measurement: Measurement, profile: Profile | None, calculator: BodyCompositionCalculator
) -> BodyComposition | None:
    if profile is None or not measurement.is_fat_scale or measurement.resistance_ohm <= 0:
        return None
    if profile.height_cm is None or profile.gender is None:
        return None
    return calculator.calculate(
        BodyMeasurementInput(
            weight_kg=measurement.weight_kg,
            height_cm=profile.height_cm,
            resistance_ohm=measurement.resistance_ohm,
            age_years=profile.age_on(measurement.measured_at.date()),
            gender=profile.gender,
        )
    )
