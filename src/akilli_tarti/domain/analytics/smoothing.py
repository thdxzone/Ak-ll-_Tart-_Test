from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import fmean

from akilli_tarti.domain.analytics.points import WeightPoint


@dataclass(frozen=True)
class PeriodAverage:
    period_start: date
    average_kg: float
    count: int


def moving_average(points: Sequence[WeightPoint], window_days: int = 7) -> list[float]:
    """Her nokta için kendisi dahil son `window_days` gündeki ölçümlerin ortalaması."""
    window = timedelta(days=window_days)
    averages: list[float] = []
    window_start = 0
    running_total = 0.0
    for index, point in enumerate(points):
        running_total += point.weight_kg
        while points[window_start].measured_at <= point.measured_at - window:
            running_total -= points[window_start].weight_kg
            window_start += 1
        averages.append(round(running_total / (index - window_start + 1), 2))
    return averages


def weekly_averages(points: Sequence[WeightPoint]) -> list[PeriodAverage]:
    return _period_averages(points, lambda day: day - timedelta(days=day.weekday()))


def monthly_averages(points: Sequence[WeightPoint]) -> list[PeriodAverage]:
    return _period_averages(points, lambda day: day.replace(day=1))


def _period_averages(
    points: Sequence[WeightPoint], period_start: Callable[[date], date]
) -> list[PeriodAverage]:
    weights_by_period: dict[date, list[float]] = defaultdict(list)
    for point in points:
        weights_by_period[period_start(point.measured_at.date())].append(point.weight_kg)
    return [
        PeriodAverage(start, round(fmean(weights), 2), len(weights))
        for start, weights in sorted(weights_by_period.items())
    ]
