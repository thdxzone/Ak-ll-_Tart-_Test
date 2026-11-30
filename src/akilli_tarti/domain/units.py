from dataclasses import dataclass
from enum import StrEnum

KG_PER_LB = 0.45359237
KG_PER_JIN = 0.5
LB_PER_STONE = 14


class WeightUnit(StrEnum):
    KG = "kg"
    JIN = "jin"
    LB = "lb"
    ST_LB = "st:lb"


_KG_PER_UNIT_VALUE = {
    WeightUnit.KG: 1.0,
    WeightUnit.JIN: KG_PER_JIN,
    WeightUnit.LB: KG_PER_LB,
    WeightUnit.ST_LB: KG_PER_LB,
}


@dataclass(frozen=True)
class WeightReading:
    """Tartının kendi birimindeki değer. st:lb için `value` toplam pound'dur."""

    value: float
    unit: WeightUnit

    @classmethod
    def from_stone_pounds(cls, stones: int, pounds: float) -> "WeightReading":
        return cls(stones * LB_PER_STONE + pounds, WeightUnit.ST_LB)

    @property
    def stones_and_pounds(self) -> tuple[int, float]:
        stones = int(self.value // LB_PER_STONE)
        return stones, round(self.value - stones * LB_PER_STONE, 1)

    def to_kg(self) -> float:
        return self.value * _KG_PER_UNIT_VALUE[self.unit]

    def display(self) -> str:
        if self.unit is WeightUnit.ST_LB:
            stones, pounds = self.stones_and_pounds
            return f"{stones} st {pounds:.1f} lb"
        return f"{format_amount(self.value)} {self.unit.value}"


def format_decimal_tr(value: float, digits: int = 1, signed: bool = False) -> str:
    sign = "+" if signed else ""
    return f"{value:{sign}.{digits}f}".replace(".", ",")


def format_amount(value: float) -> str:
    text = f"{value:.2f}"
    return text[:-1] if text.endswith("0") else text
