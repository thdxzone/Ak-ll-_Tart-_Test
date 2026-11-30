from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy.orm import Session

from akilli_tarti.domain.alerts import Alert, AlertRule, evaluate_rules
from akilli_tarti.domain.analytics.goals import GoalSpec, GoalStatus, evaluate_goal
from akilli_tarti.domain.analytics.points import WeightPoint
from akilli_tarti.domain.analytics.smoothing import (
    PeriodAverage,
    monthly_averages,
    moving_average,
    weekly_averages,
)
from akilli_tarti.domain.analytics.statistics import WeightSummary, period_changes, summarize
from akilli_tarti.domain.analytics.trend import recent_trend
from akilli_tarti.domain.bmi import BMI_BANDS, calculate_bmi, classify_bmi
from akilli_tarti.domain.body_composition import BodyCompositionCalculator
from akilli_tarti.domain.models import Goal, Measurement, Profile
from akilli_tarti.domain.units import format_decimal_tr
from akilli_tarti.repositories.measurement_repo import MeasurementCriteria, MeasurementRepository
from akilli_tarti.repositories.profile_repo import ProfileRepository
from akilli_tarti.services.measurement_views import DateRange, to_point, to_view
from akilli_tarti.services.settings_store import AccountSettings


@dataclass(frozen=True)
class InsightContext:
    account_id: int
    calculator: BodyCompositionCalculator
    rules: Sequence[AlertRule]
    settings: AccountSettings
    now: datetime


@dataclass(frozen=True)
class GoalView:
    direction: str
    target_kg: float
    target_date: date | None
    start_kg: float | None
    start_date: date
    status: str
    progress_percent: float | None
    remaining_kg: float | None
    estimated_date: date | None


@dataclass(frozen=True)
class TrendView:
    weekly_rate_kg: float
    direction: str
    arrow: str


@dataclass(frozen=True)
class ProfileCard:
    id: int
    nickname: str
    full_name: str
    gender: str | None
    birth_date: date
    age: int
    height_cm: float | None
    color: str
    icon: str
    is_active: bool
    measurement_count: int
    last_weight_kg: float | None
    last_measured_at: datetime | None
    bmi: float | None
    bmi_label: str | None
    bmi_category: str | None
    trend: TrendView | None
    goal: GoalView | None


@dataclass(frozen=True)
class SeriesPoint:
    measurement_id: int
    measured_at: datetime
    weight_kg: float
    moving_average_kg: float
    bmi: float | None
    body_fat_percent: float | None
    body_water_percent: float | None
    skeletal_muscle_kg: float | None
    bmr_kcal: int | None
    resistance_ohm: int


@dataclass(frozen=True)
class BmiBandView:
    category: str
    label: str
    lower: float
    upper: float | None


@dataclass(frozen=True)
class Dashboard:
    profile: ProfileCard
    summary: WeightSummary | None
    period_changes: dict[int, float | None]
    alerts: list[Alert]
    series: list[SeriesPoint]
    weekly_averages: list[PeriodAverage]
    monthly_averages: list[PeriodAverage]
    bmi_bands: list[BmiBandView]


class CompareMode(StrEnum):
    ABSOLUTE = "absolute"
    PERCENT = "percent"


@dataclass(frozen=True)
class ComparePoint:
    measured_at: datetime
    value: float


@dataclass(frozen=True)
class CompareSeries:
    profile_id: int
    nickname: str
    color: str
    points: list[ComparePoint]


@dataclass(frozen=True)
class Notification:
    profile_id: int
    nickname: str
    icon: str
    color: str
    kind: str
    severity: str
    title: str
    message: str
    measurement_id: int | None


def build_profile_cards(session: Session, ctx: InsightContext) -> list[ProfileCard]:
    return [
        build_profile_card(profile, _profile_measurements(session, profile), ctx)
        for profile in ProfileRepository(session, ctx.account_id).list_all()
    ]


def build_profile_card(
    profile: Profile, measurements: Sequence[Measurement], ctx: InsightContext
) -> ProfileCard:
    points = [to_point(m) for m in measurements]
    latest = points[-1] if points else None
    bmi = calculate_bmi(latest.weight_kg, profile.height_cm) if latest and profile.height_cm else None
    category = classify_bmi(bmi) if bmi is not None else None
    return ProfileCard(
        id=profile.id,
        nickname=profile.nickname,
        full_name=profile.full_name,
        gender=profile.gender.value if profile.gender else None,
        birth_date=profile.birth_date,
        age=profile.age_on(ctx.now.date()),
        height_cm=profile.height_cm,
        color=profile.color,
        icon=profile.icon,
        is_active=ctx.settings.active_profile_id == profile.id,
        measurement_count=len(points),
        last_weight_kg=latest.weight_kg if latest else None,
        last_measured_at=latest.measured_at if latest else None,
        bmi=bmi,
        bmi_label=category.label if category else None,
        bmi_category=category.value if category else None,
        trend=_trend_view(points, ctx.now),
        goal=_goal_view(profile.goal, points, ctx),
    )


def build_dashboard(
    session: Session, profile: Profile, date_range: DateRange, tags: tuple[str, ...], ctx: InsightContext
) -> Dashboard:
    all_measurements = _profile_measurements(session, profile)
    filtered = _profile_measurements(session, profile, tags) if tags else all_measurements
    filtered_points = [to_point(m) for m in filtered]
    averages = moving_average(filtered_points)
    series = [
        _series_point(measurement, average, profile, ctx)
        for measurement, average in zip(filtered, averages, strict=True)
        if date_range.contains(measurement.measured_at)
    ]
    range_points = [p for p in filtered_points if date_range.contains(p.measured_at)]
    all_points = [to_point(m) for m in all_measurements]
    return Dashboard(
        profile=build_profile_card(profile, all_measurements, ctx),
        summary=summarize(range_points),
        period_changes=period_changes(filtered_points, ctx.now),
        alerts=_alerts(all_points, ctx),
        series=series,
        weekly_averages=weekly_averages(range_points),
        monthly_averages=monthly_averages(range_points),
        bmi_bands=[
            BmiBandView(band.category.value, band.category.label, band.lower, _finite(band.upper))
            for band in BMI_BANDS
        ],
    )


def build_comparison(
    session: Session, account_id: int, profile_ids: list[int], date_range: DateRange, mode: CompareMode
) -> list[CompareSeries]:
    profiles = ProfileRepository(session, account_id).get_many(profile_ids)
    measurements = MeasurementRepository(session, account_id)
    result: list[CompareSeries] = []
    for profile in profiles:
        rows = measurements.find(
            MeasurementCriteria(
                profile_ids=(profile.id,), start=date_range.start_at, end=date_range.end_before
            )
        )
        result.append(
            CompareSeries(profile.id, profile.nickname, profile.color, _compare_points(rows, mode))
        )
    return result


def build_notifications(session: Session, ctx: InsightContext) -> list[Notification]:
    notifications: list[Notification] = []
    for profile in ProfileRepository(session, ctx.account_id).list_all():
        points = [to_point(m) for m in _profile_measurements(session, profile)]
        goal = _goal_view(profile.goal, points, ctx)
        if goal is not None and goal.status in _GOAL_NOTICES:
            title, severity = _GOAL_NOTICES[goal.status]
            notifications.append(
                _notification(profile, "goal", severity, title, _goal_message(goal), None)
            )
        for alert in _alerts(points, ctx):
            notifications.append(
                _notification(
                    profile, "alert", alert.severity.value, alert.title, alert.message, alert.measurement_id
                )
            )
    return notifications


_GOAL_NOTICES: dict[str, tuple[str, str]] = {
    GoalStatus.ACHIEVED.value: ("Hedefe ulaşıldı 🎯", "success"),
    GoalStatus.OVERDUE.value: ("Hedef tarihi geçti", "warning"),
}


def _goal_message(goal: GoalView) -> str:
    target = format_decimal_tr(goal.target_kg)
    if goal.status == GoalStatus.ACHIEVED:
        return f"{target} kg hedefine ulaşıldı."
    remaining = format_decimal_tr(abs(goal.remaining_kg or 0))
    return f"{goal.target_date:%d.%m.%Y} tarihli {target} kg hedefine {remaining} kg kaldı."


def _notification(
    profile: Profile, kind: str, severity: str, title: str, message: str, measurement_id: int | None
) -> Notification:
    return Notification(
        profile.id, profile.nickname, profile.icon, profile.color, kind, severity, title, message, measurement_id
    )


def _profile_measurements(
    session: Session, profile: Profile, tags: tuple[str, ...] = ()
) -> list[Measurement]:
    criteria = MeasurementCriteria(profile_ids=(profile.id,), tags=tags)
    return MeasurementRepository(session, profile.account_id).find(criteria)


def _series_point(
    measurement: Measurement, moving_avg: float, profile: Profile, ctx: InsightContext
) -> SeriesPoint:
    view = to_view(measurement, profile, ctx.calculator)
    return SeriesPoint(
        measurement_id=view.id,
        measured_at=view.measured_at,
        weight_kg=view.weight_kg,
        moving_average_kg=moving_avg,
        bmi=view.bmi,
        body_fat_percent=view.body_fat_percent,
        body_water_percent=view.body_water_percent,
        skeletal_muscle_kg=view.skeletal_muscle_kg,
        bmr_kcal=view.bmr_kcal,
        resistance_ohm=view.resistance_ohm,
    )


def _alerts(points: Sequence[WeightPoint], ctx: InsightContext) -> list[Alert]:
    return evaluate_rules(
        ctx.rules,
        points,
        ctx.settings.alert_parameters,
        set(ctx.settings.disabled_alert_rules),
        ctx.now,
    )


def _trend_view(points: Sequence[WeightPoint], now: datetime) -> TrendView | None:
    trend = recent_trend(points, now)
    if trend is None:
        return None
    return TrendView(trend.weekly_rate_kg, trend.direction.value, trend.direction.arrow)


def _goal_view(goal: Goal | None, points: Sequence[WeightPoint], ctx: InsightContext) -> GoalView | None:
    if goal is None:
        return None
    start_kg = goal.start_kg if goal.start_kg is not None else _first_weight_since(points, goal.start_date)
    trend = recent_trend(points, ctx.now)
    progress = evaluate_goal(
        GoalSpec(goal.direction, goal.target_kg, start_kg, goal.target_date),
        current_kg=points[-1].weight_kg if points else None,
        daily_slope_kg=trend.daily_slope_kg if trend else None,
        today=ctx.now.date(),
        maintain_tolerance_kg=ctx.settings.goal_maintain_tolerance_kg,
    )
    return GoalView(
        direction=goal.direction.value,
        target_kg=goal.target_kg,
        target_date=goal.target_date,
        start_kg=start_kg,
        start_date=goal.start_date,
        status=progress.status.value,
        progress_percent=progress.progress_percent,
        remaining_kg=progress.remaining_kg,
        estimated_date=progress.estimated_date,
    )


def _first_weight_since(points: Sequence[WeightPoint], start: date) -> float | None:
    return next((p.weight_kg for p in points if p.measured_at.date() >= start), None)


def _compare_points(rows: Sequence[Measurement], mode: CompareMode) -> list[ComparePoint]:
    if not rows:
        return []
    baseline = rows[0].weight_kg
    if mode is CompareMode.PERCENT:
        return [
            ComparePoint(m.measured_at, round((m.weight_kg - baseline) / baseline * 100, 2)) for m in rows
        ]
    return [ComparePoint(m.measured_at, m.weight_kg) for m in rows]


def _finite(value: float) -> float | None:
    return None if value == float("inf") else value
