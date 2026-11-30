from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from akilli_tarti.domain.analytics.points import WeightPoint, points_since

TREND_WINDOW_DAYS = 30
MIN_TREND_SPAN_DAYS = 3
STABLE_RATE_KG_PER_WEEK = 0.1
_SECONDS_PER_DAY = 86_400


class TrendDirection(StrEnum):
    UP = "up"
    DOWN = "down"
    STABLE = "stable"

    @property
    def arrow(self) -> str:
        return {"up": "↑", "down": "↓", "stable": "→"}[self.value]


@dataclass(frozen=True)
class Trend:
    daily_slope_kg: float
    weekly_rate_kg: float
    direction: TrendDirection


def linear_daily_slope(points: Sequence[WeightPoint]) -> float | None:
    """En küçük kareler doğrusunun eğimi (kg/gün)."""
    if len(points) < 2:
        return None
    origin = points[0].measured_at
    days = [(point.measured_at - origin).total_seconds() / _SECONDS_PER_DAY for point in points]
    if days[-1] - days[0] < MIN_TREND_SPAN_DAYS:
        return None
    weights = [point.weight_kg for point in points]
    mean_day = sum(days) / len(days)
    mean_weight = sum(weights) / len(weights)
    covariance = sum((d - mean_day) * (w - mean_weight) for d, w in zip(days, weights, strict=True))
    variance = sum((d - mean_day) ** 2 for d in days)
    return covariance / variance


def recent_trend(
    points: Sequence[WeightPoint], now: datetime, window_days: int = TREND_WINDOW_DAYS
) -> Trend | None:
    slope = linear_daily_slope(points_since(points, now - timedelta(days=window_days)))
    if slope is None:
        return None
    weekly_rate = slope * 7
    return Trend(slope, round(weekly_rate, 2), classify_weekly_rate(weekly_rate))


def classify_weekly_rate(weekly_rate_kg: float) -> TrendDirection:
    if weekly_rate_kg > STABLE_RATE_KG_PER_WEEK:
        return TrendDirection.UP
    if weekly_rate_kg < -STABLE_RATE_KG_PER_WEEK:
        return TrendDirection.DOWN
    return TrendDirection.STABLE
