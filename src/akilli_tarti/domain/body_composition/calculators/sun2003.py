from akilli_tarti.domain.body_composition import (
    BodyComposition,
    BodyMeasurementInput,
    register_calculator,
)
from akilli_tarti.domain.enums import Gender

_PLAUSIBLE_FAT_PERCENT = (2.0, 75.0)

# (sabit, boy²/R katsayısı, kilo katsayısı, R katsayısı)
_FAT_FREE_MASS = {
    Gender.MALE: (-10.68, 0.65, 0.26, 0.02),
    Gender.FEMALE: (-9.53, 0.69, 0.17, 0.02),
}
# (sabit, boy²/R katsayısı, kilo katsayısı)
_TOTAL_BODY_WATER = {
    Gender.MALE: (1.203, 0.449, 0.176),
    Gender.FEMALE: (3.747, 0.450, 0.113),
}


@register_calculator
class Sun2003Calculator:
    """Yağsız kütle ve vücut suyu: Sun SS ve ark., Am J Clin Nutr 2003;77:331-340 (NHANES III).
    İskelet kası: Janssen I ve ark., J Appl Physiol 2000;89:465-471.

    Hepsi boy (cm), kilo (kg) ve tek frekanslı direnç (Ω) ile tahmindir.
    """

    code = "sun2003"
    name = "Sun 2003 + Janssen 2000 (BIA)"

    def calculate(self, data: BodyMeasurementInput) -> BodyComposition | None:
        if data.resistance_ohm <= 0 or data.weight_kg <= 0:
            return None
        impedance_index = data.height_cm**2 / data.resistance_ohm
        fat_free_mass = _fat_free_mass(data, impedance_index)
        fat_percent = (data.weight_kg - fat_free_mass) / data.weight_kg * 100
        lower, upper = _PLAUSIBLE_FAT_PERCENT
        if not lower <= fat_percent <= upper:
            return None
        water_percent = _total_body_water(data, impedance_index) / data.weight_kg * 100
        return BodyComposition(
            fat_free_mass_kg=round(fat_free_mass, 1),
            body_fat_percent=round(fat_percent, 1),
            body_water_percent=round(water_percent, 1),
            skeletal_muscle_kg=round(_skeletal_muscle(data, impedance_index), 1),
        )


def _fat_free_mass(data: BodyMeasurementInput, impedance_index: float) -> float:
    intercept, k_index, k_weight, k_resistance = _FAT_FREE_MASS[data.gender]
    return intercept + k_index * impedance_index + k_weight * data.weight_kg + k_resistance * data.resistance_ohm


def _total_body_water(data: BodyMeasurementInput, impedance_index: float) -> float:
    intercept, k_index, k_weight = _TOTAL_BODY_WATER[data.gender]
    return intercept + k_index * impedance_index + k_weight * data.weight_kg


def _skeletal_muscle(data: BodyMeasurementInput, impedance_index: float) -> float:
    is_male = 1 if data.gender is Gender.MALE else 0
    return 0.401 * impedance_index + 3.825 * is_male - 0.071 * data.age_years + 5.102
