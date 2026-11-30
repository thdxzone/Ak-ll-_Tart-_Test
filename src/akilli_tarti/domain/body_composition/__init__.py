from dataclasses import dataclass
from typing import Protocol, TypeVar

from akilli_tarti.domain.enums import Gender
from akilli_tarti.domain.plugins import import_submodules


@dataclass(frozen=True)
class BodyMeasurementInput:
    weight_kg: float
    height_cm: float
    resistance_ohm: int
    age_years: int
    gender: Gender


@dataclass(frozen=True)
class BodyComposition:
    fat_free_mass_kg: float
    body_fat_percent: float
    body_water_percent: float | None = None
    skeletal_muscle_kg: float | None = None


class BodyCompositionCalculator(Protocol):
    code: str
    name: str

    def calculate(self, data: BodyMeasurementInput) -> BodyComposition | None: ...


_CALCULATORS: dict[str, type[BodyCompositionCalculator]] = {}


CalculatorType = TypeVar("CalculatorType", bound=type[BodyCompositionCalculator])


def register_calculator(cls: CalculatorType) -> CalculatorType:
    _CALCULATORS[cls.code] = cls
    return cls


def get_calculator(code: str) -> BodyCompositionCalculator:
    import_submodules(f"{__name__}.calculators")
    try:
        return _CALCULATORS[code]()
    except KeyError:
        available = ", ".join(sorted(_CALCULATORS))
        raise ValueError(f"Bilinmeyen hesaplayıcı '{code}'. Mevcut: {available}") from None
