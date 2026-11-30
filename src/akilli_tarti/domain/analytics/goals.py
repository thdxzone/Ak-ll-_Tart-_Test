import math
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from akilli_tarti.domain.enums import GoalDirection

MAX_ESTIMATE_DAYS = 3650


class GoalStatus(StrEnum):
    NO_DATA = "no_data"
    IN_PROGRESS = "in_progress"
    ACHIEVED = "achieved"
    OVERDUE = "overdue"
    MAINTAINING = "maintaining"
    OFF_TRACK = "off_track"


@dataclass(frozen=True)
class GoalSpec:
    direction: GoalDirection
    target_kg: float
    start_kg: float | None
    target_date: date | None


@dataclass(frozen=True)
class GoalProgress:
    status: GoalStatus
    progress_percent: float | None
    remaining_kg: float | None
    estimated_date: date | None


def evaluate_goal(
    goal: GoalSpec,
    current_kg: float | None,
    daily_slope_kg: float | None,
    today: date,
    maintain_tolerance_kg: float,
) -> GoalProgress:
    if current_kg is None:
        return GoalProgress(GoalStatus.NO_DATA, None, None, None)
    remaining = round(goal.target_kg - current_kg, 2)
    if goal.direction is GoalDirection.MAINTAIN:
        status = GoalStatus.MAINTAINING if abs(remaining) <= maintain_tolerance_kg else GoalStatus.OFF_TRACK
        return GoalProgress(status, None, remaining, None)
    if _is_reached(goal.direction, current_kg, goal.target_kg):
        return GoalProgress(GoalStatus.ACHIEVED, 100.0, 0.0, None)
    is_overdue = goal.target_date is not None and today > goal.target_date
    return GoalProgress(
        status=GoalStatus.OVERDUE if is_overdue else GoalStatus.IN_PROGRESS,
        progress_percent=_progress_percent(goal, current_kg),
        remaining_kg=remaining,
        estimated_date=estimate_arrival(remaining, daily_slope_kg, today),
    )


def estimate_arrival(remaining_kg: float, daily_slope_kg: float | None, today: date) -> date | None:
    if not daily_slope_kg or remaining_kg * daily_slope_kg <= 0:
        return None
    days = math.ceil(remaining_kg / daily_slope_kg)
    if days > MAX_ESTIMATE_DAYS:
        return None
    return today + timedelta(days=days)


def _is_reached(direction: GoalDirection, current_kg: float, target_kg: float) -> bool:
    if direction is GoalDirection.LOSE:
        return current_kg <= target_kg
    return current_kg >= target_kg


def _progress_percent(goal: GoalSpec, current_kg: float) -> float | None:
    if goal.start_kg is None or goal.start_kg == goal.target_kg:
        return None
    done_ratio = (current_kg - goal.start_kg) / (goal.target_kg - goal.start_kg)
    return round(min(max(done_ratio * 100, 0.0), 100.0), 1)
