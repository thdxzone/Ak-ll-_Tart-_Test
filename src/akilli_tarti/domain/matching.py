from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class ProfileWeight:
    profile_id: int
    last_weight_kg: float


@dataclass(frozen=True)
class MatchResult:
    assigned_profile_id: int | None
    suggested_profile_id: int | None


def match_measurement(
    weight_kg: float,
    active_profile_id: int | None,
    latest_weights: Iterable[ProfileWeight],
    tolerance_kg: float,
) -> MatchResult:
    closest = find_closest_profile(weight_kg, latest_weights, tolerance_kg)
    suggestion = closest if closest != active_profile_id else None
    return MatchResult(assigned_profile_id=active_profile_id, suggested_profile_id=suggestion)


def find_closest_profile(
    weight_kg: float, latest_weights: Iterable[ProfileWeight], tolerance_kg: float
) -> int | None:
    candidates = [
        candidate
        for candidate in latest_weights
        if abs(candidate.last_weight_kg - weight_kg) <= tolerance_kg
    ]
    if not candidates:
        return None
    closest = min(candidates, key=lambda candidate: abs(candidate.last_weight_kg - weight_kg))
    return closest.profile_id
