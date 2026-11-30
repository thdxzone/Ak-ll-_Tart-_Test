from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class WeightPoint:
    measured_at: datetime
    weight_kg: float
    measurement_id: int | None = None
    is_verified: bool = False


def points_since(points: Sequence[WeightPoint], start: datetime) -> list[WeightPoint]:
    return [point for point in points if point.measured_at >= start]
