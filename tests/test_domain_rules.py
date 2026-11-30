from datetime import date, datetime, timedelta

import pytest

from akilli_tarti.domain.bmi import BmiCategory, calculate_bmi, classify_bmi
from akilli_tarti.domain.body_composition import BodyMeasurementInput, get_calculator
from akilli_tarti.domain.dedup import DuplicateGuard
from akilli_tarti.domain.enums import Gender
from akilli_tarti.domain.matching import ProfileWeight, match_measurement
from akilli_tarti.domain.units import WeightReading, WeightUnit

T0 = datetime(2026, 1, 1, 8, 0)
MAC = "AA:BB:CC:DD:EE:FF"


class TestDuplicateGuard:
    def test_repeated_locked_packet_is_duplicate(self) -> None:
        guard = DuplicateGuard(timedelta(minutes=10))

        assert guard.register(MAC, 5, T0) is True
        assert guard.register(MAC, 5, T0 + timedelta(seconds=2)) is False

    def test_same_sequence_after_window_is_new_measurement(self) -> None:
        guard = DuplicateGuard(timedelta(minutes=10))
        guard.register(MAC, 5, T0)

        assert guard.register(MAC, 5, T0 + timedelta(hours=3)) is True

    def test_different_scale_same_sequence_is_new(self) -> None:
        guard = DuplicateGuard(timedelta(minutes=10))
        guard.register(MAC, 5, T0)

        assert guard.register("11:22:33:44:55:66", 5, T0) is True

    def test_seeded_entries_survive_restart(self) -> None:
        guard = DuplicateGuard(timedelta(minutes=10))
        guard.seed([(MAC, 9, T0)])

        assert guard.register(MAC, 9, T0 + timedelta(minutes=1)) is False


class TestMatching:
    latest = [ProfileWeight(1, 80.0), ProfileWeight(2, 60.0)]

    def test_assigns_to_active_without_suggestion_when_closest(self) -> None:
        result = match_measurement(79.0, 1, self.latest, tolerance_kg=3)

        assert result.assigned_profile_id == 1
        assert result.suggested_profile_id is None

    def test_suggests_other_profile_within_tolerance(self) -> None:
        result = match_measurement(61.5, 1, self.latest, tolerance_kg=3)

        assert result.assigned_profile_id == 1
        assert result.suggested_profile_id == 2

    def test_no_suggestion_outside_tolerance(self) -> None:
        assert match_measurement(70.0, 1, self.latest, tolerance_kg=3).suggested_profile_id is None

    def test_without_active_profile_measurement_is_unassigned(self) -> None:
        result = match_measurement(80.5, None, self.latest, tolerance_kg=3)

        assert result.assigned_profile_id is None
        assert result.suggested_profile_id == 1


def test_bmi_and_category() -> None:
    bmi = calculate_bmi(78.4, 178)

    assert bmi == 24.7
    assert classify_bmi(bmi) is BmiCategory.NORMAL
    assert classify_bmi(18.4) is BmiCategory.UNDERWEIGHT
    assert classify_bmi(25.0) is BmiCategory.OVERWEIGHT
    assert classify_bmi(30.0) is BmiCategory.OBESE


def test_weight_reading_display() -> None:
    assert WeightReading(78.4, WeightUnit.KG).display() == "78.4 kg"
    assert WeightReading(78.45, WeightUnit.KG).display() == "78.45 kg"


class TestBodyComposition:
    def test_sun2003_male_example(self) -> None:
        calculator = get_calculator("sun2003")
        result = calculator.calculate(
            BodyMeasurementInput(weight_kg=78, height_cm=178, resistance_ohm=480, age_years=40, gender=Gender.MALE)
        )

        assert result is not None
        assert result.fat_free_mass_kg == pytest.approx(62.2, abs=0.2)
        assert result.body_fat_percent == pytest.approx(20.3, abs=0.3)

    def test_missing_resistance_returns_none(self) -> None:
        calculator = get_calculator("sun2003")
        data = BodyMeasurementInput(weight_kg=78, height_cm=178, resistance_ohm=0, age_years=40, gender=Gender.MALE)

        assert calculator.calculate(data) is None

    def test_unknown_calculator_lists_available(self) -> None:
        with pytest.raises(ValueError, match="sun2003"):
            get_calculator("does-not-exist")


def test_profile_age() -> None:
    from akilli_tarti.domain.models import Profile

    profile = Profile(birth_date=date(1990, 6, 15))

    assert profile.age_on(date(2026, 6, 14)) == 35
    assert profile.age_on(date(2026, 6, 15)) == 36
