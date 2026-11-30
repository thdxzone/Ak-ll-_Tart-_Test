import math
from dataclasses import dataclass
from enum import StrEnum


class BmiCategory(StrEnum):
    UNDERWEIGHT = "underweight"
    NORMAL = "normal"
    OVERWEIGHT = "overweight"
    OBESE = "obese"

    @property
    def label(self) -> str:
        return _CATEGORY_LABELS[self]


_CATEGORY_LABELS = {
    BmiCategory.UNDERWEIGHT: "Zayıf",
    BmiCategory.NORMAL: "Normal",
    BmiCategory.OVERWEIGHT: "Fazla kilolu",
    BmiCategory.OBESE: "Obez",
}


@dataclass(frozen=True)
class BmiBand:
    category: BmiCategory
    lower: float
    upper: float


BMI_BANDS: tuple[BmiBand, ...] = (
    BmiBand(BmiCategory.UNDERWEIGHT, 0.0, 18.5),
    BmiBand(BmiCategory.NORMAL, 18.5, 25.0),
    BmiBand(BmiCategory.OVERWEIGHT, 25.0, 30.0),
    BmiBand(BmiCategory.OBESE, 30.0, math.inf),
)


def calculate_bmi(weight_kg: float, height_cm: float) -> float:
    height_m = height_cm / 100
    return round(weight_kg / (height_m * height_m), 1)


def classify_bmi(bmi: float) -> BmiCategory:
    return next(band.category for band in BMI_BANDS if bmi < band.upper)
