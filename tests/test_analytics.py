from datetime import date, datetime, timedelta

import pytest

from akilli_tarti.domain.alerts import evaluate_rules, load_rules
from akilli_tarti.domain.analytics.goals import GoalSpec, GoalStatus, evaluate_goal
from akilli_tarti.domain.analytics.points import WeightPoint
from akilli_tarti.domain.analytics.smoothing import monthly_averages, moving_average, weekly_averages
from akilli_tarti.domain.analytics.statistics import change_over_days, summarize
from akilli_tarti.domain.analytics.trend import TrendDirection, linear_daily_slope, recent_trend
from akilli_tarti.domain.enums import GoalDirection

NOW = datetime(2026, 3, 31, 9, 0)


def daily_points(weights: list[float], end: datetime = NOW) -> list[WeightPoint]:
    start = end - timedelta(days=len(weights) - 1)
    return [
        WeightPoint(start + timedelta(days=index), weight, measurement_id=index + 1)
        for index, weight in enumerate(weights)
    ]


class TestTrend:
    def test_slope_of_steady_loss(self) -> None:
        points = daily_points([80 - 0.1 * day for day in range(15)])

        assert linear_daily_slope(points) == pytest.approx(-0.1)

    def test_recent_trend_direction(self) -> None:
        trend = recent_trend(daily_points([80 - 0.1 * day for day in range(15)]), NOW)

        assert trend is not None
        assert trend.weekly_rate_kg == pytest.approx(-0.7)
        assert trend.direction is TrendDirection.DOWN
        assert trend.direction.arrow == "↓"

    def test_too_short_span_has_no_trend(self) -> None:
        assert linear_daily_slope(daily_points([80, 79])) is None


class TestSmoothingAndStats:
    def test_moving_average_uses_trailing_window(self) -> None:
        averages = moving_average(daily_points([70, 72, 74, 76, 78, 80, 82, 84]), window_days=7)

        assert averages[0] == 70
        assert averages[6] == 76
        assert averages[7] == 78

    def test_weekly_averages_group_by_monday(self) -> None:
        points = [
            WeightPoint(datetime(2026, 3, 2, 8), 80),
            WeightPoint(datetime(2026, 3, 8, 8), 82),
            WeightPoint(datetime(2026, 3, 9, 8), 79),
        ]

        weeks = weekly_averages(points)

        assert [(w.period_start, w.average_kg, w.count) for w in weeks] == [
            (date(2026, 3, 2), 81.0, 2),
            (date(2026, 3, 9), 79.0, 1),
        ]

    def test_monthly_averages_group_by_first_day(self) -> None:
        points = [
            WeightPoint(datetime(2026, 2, 27, 8), 80),
            WeightPoint(datetime(2026, 3, 1, 8), 79),
            WeightPoint(datetime(2026, 3, 31, 8), 77),
        ]

        months = monthly_averages(points)

        assert [(m.period_start, m.average_kg, m.count) for m in months] == [
            (date(2026, 2, 1), 80.0, 1),
            (date(2026, 3, 1), 78.0, 2),
        ]

    def test_change_over_days_uses_measurement_before_cutoff(self) -> None:
        points = daily_points([82, 81, 80, 79, 78, 77, 76, 75, 74, 73])

        assert change_over_days(points, 7, NOW) == -7

    def test_summary(self) -> None:
        summary = summarize(daily_points([80, 78, 79]))

        assert summary is not None
        assert (summary.min_kg, summary.max_kg, summary.average_kg) == (78, 80, 79)
        assert summary.change_from_start_kg == -1


class TestGoals:
    def test_progress_and_estimate(self) -> None:
        goal = GoalSpec(GoalDirection.LOSE, target_kg=75, start_kg=80, target_date=None)

        progress = evaluate_goal(goal, current_kg=78, daily_slope_kg=-0.1, today=date(2026, 3, 31), maintain_tolerance_kg=1)

        assert progress.status is GoalStatus.IN_PROGRESS
        assert progress.progress_percent == 40.0
        assert progress.remaining_kg == -3
        assert progress.estimated_date == date(2026, 4, 30)

    def test_achieved(self) -> None:
        goal = GoalSpec(GoalDirection.GAIN, target_kg=60, start_kg=55, target_date=None)

        assert evaluate_goal(goal, 60.2, None, date(2026, 3, 31), 1).status is GoalStatus.ACHIEVED

    def test_overdue(self) -> None:
        goal = GoalSpec(GoalDirection.LOSE, target_kg=70, start_kg=80, target_date=date(2026, 3, 1))

        assert evaluate_goal(goal, 75, -0.1, date(2026, 3, 31), 1).status is GoalStatus.OVERDUE

    def test_no_estimate_when_moving_away(self) -> None:
        goal = GoalSpec(GoalDirection.LOSE, target_kg=70, start_kg=80, target_date=None)

        assert evaluate_goal(goal, 78, 0.05, date(2026, 3, 31), 1).estimated_date is None

    def test_maintain_within_tolerance(self) -> None:
        goal = GoalSpec(GoalDirection.MAINTAIN, target_kg=70, start_kg=70, target_date=None)

        assert evaluate_goal(goal, 70.8, None, date(2026, 3, 31), 1).status is GoalStatus.MAINTAINING
        assert evaluate_goal(goal, 71.5, None, date(2026, 3, 31), 1).status is GoalStatus.OFF_TRACK


class TestAlertRules:
    rules = load_rules()

    def codes(self, points: list[WeightPoint], now: datetime = NOW, **kwargs: object) -> set[str]:
        alerts = evaluate_rules(self.rules, points, kwargs.get("overrides", {}), kwargs.get("disabled", set()), now)
        return {alert.rule_code for alert in alerts}

    def test_registry_discovers_builtin_rules(self) -> None:
        assert {rule.code for rule in self.rules} >= {"rapid_change", "inactivity", "outlier"}

    def test_stable_history_has_no_alerts(self) -> None:
        assert self.codes(daily_points([80.0, 80.2, 79.9, 80.1, 80.0, 79.8, 80.1])) == set()

    def test_rapid_change(self) -> None:
        assert "rapid_change" in self.codes(daily_points([80, 79.5, 79, 78.5, 78, 77.5, 77]))

    def test_inactivity(self) -> None:
        points = daily_points([80, 80.1, 79.9], end=NOW - timedelta(days=10))

        assert "inactivity" in self.codes(points)

    def test_outlier_points_to_measurement(self) -> None:
        points = daily_points([80, 80.2, 79.9, 80.1, 80.0, 62.0])
        alerts = evaluate_rules(self.rules, points, {}, set(), NOW)
        outlier = next(alert for alert in alerts if alert.rule_code == "outlier")

        assert outlier.measurement_id == points[-1].measurement_id

    def test_verified_outlier_is_silenced(self) -> None:
        points = daily_points([80, 80.2, 79.9, 80.1, 80.0])
        points.append(WeightPoint(NOW + timedelta(hours=1), 62.0, measurement_id=99, is_verified=True))

        assert "outlier" not in self.codes(points, now=NOW + timedelta(hours=1))

    def test_thresholds_and_disable_from_settings(self) -> None:
        points = daily_points([80, 79.5, 79, 78.5, 78, 77.5, 77])

        assert "rapid_change" not in self.codes(points, overrides={"rapid_change": {"percent": 10}})
        assert "rapid_change" not in self.codes(points, disabled={"rapid_change"})
