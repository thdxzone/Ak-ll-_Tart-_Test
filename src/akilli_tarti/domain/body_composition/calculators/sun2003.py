from akilli_tarti.domain.body_composition import (
    BodyComposition,
    BodyMeasurementInput,
    register_calculator,
)
from akilli_tarti.domain.enums import Gender

_PLAUSIBLE_FAT_PERCENT = (2.0, 75.0)


@register_calculator
class Sun2003Calculator:
    """Sun SS ve ark., Am J Clin Nutr 2003;77:331-340 (NHANES III BIA denklemleri).

    FFM = a + b·boy²/R + c·kilo + d·R  (boy cm, R ohm)
    """

    code = "sun2003"
    name = "Sun 2003 (NHANES III)"

    _COEFFICIENTS: dict[Gender, tuple[float, float, float, float]] = {
        Gender.MALE: (-10.68, 0.65, 0.26, 0.02),
        Gender.FEMALE: (-9.53, 0.69, 0.17, 0.02),
    }

    def calculate(self, data: BodyMeasurementInput) -> BodyComposition | None:
        if data.resistance_ohm <= 0 or data.weight_kg <= 0:
            return None
        intercept, k_index, k_weight, k_resistance = self._COEFFICIENTS[data.gender]
        fat_free_mass = (
            intercept
            + k_index * data.height_cm**2 / data.resistance_ohm
            + k_weight * data.weight_kg
            + k_resistance * data.resistance_ohm
        )
        fat_percent = (data.weight_kg - fat_free_mass) / data.weight_kg * 100
        lower, upper = _PLAUSIBLE_FAT_PERCENT
        if not lower <= fat_percent <= upper:
            return None
        return BodyComposition(round(fat_free_mass, 1), round(fat_percent, 1))
