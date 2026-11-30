from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import fmean

from akilli_tarti.domain.analytics.points import WeightPoint

CHANGE_PERIODS_DAYS = (7, 30, 90)


@dataclass(frozen=True)
class WeightSummary:
    current_kg: float
    first_kg: float
    change_from_start_kg: float
    min_kg: float
    max_kg: float
    average_kg: float
    count: int


def summarize(points: Sequence[WeightPoint]) -> WeightSummary | None:
    if not points:
        return None
    weights = [point.weight_kg for point in points]
    return WeightSummary(
        current_kg=weights[-1],
        first_kg=weights[0],
        change_from_start_kg=round(weights[-1] - weights[0], 2),
        min_kg=min(weights),
        max_kg=max(weights),
        average_kg=round(fmean(weights), 2),
        count=len(weights),
    )


def change_over_days(points: Sequence[WeightPoint], days: int, now: datetime) -> float | None:
    """Son ölçüm ile `days` gün önceki referans ölçüm arasındaki fark.

    Referans: kesme anından önceki son ölçüm; yoksa pencere içindeki ilk ölçüm.
    """
    if len(points) < 2:
        return None
    cutoff = now - timedelta(days=days)
    before_cutoff = [point for point in points if point.measured_at <= cutoff]
    in_window = [point for point in points if point.measured_at > cutoff]
    if not in_window:
        return None
    baseline = before_cutoff[-1] if before_cutoff else in_window[0]
    latest = points[-1]
    if baseline is latest:
        return None
    return round(latest.weight_kg - baseline.weight_kg, 2)


def period_changes(points: Sequence[WeightPoint], now: datetime) -> dict[int, float | None]:
    return {days: change_over_days(points, days, now) for days in CHANGE_PERIODS_DAYS}
