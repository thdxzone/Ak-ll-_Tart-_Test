from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

from akilli_tarti.domain.alerts import Alert, AlertRule, AlertSeverity, RuleParameter, register_rule
from akilli_tarti.domain.analytics.points import WeightPoint, points_since
from akilli_tarti.domain.units import format_decimal_tr


@register_rule
class RapidChangeRule(AlertRule):
    code = "rapid_change"
    title = "Ani kilo değişimi"
    parameters = (
        RuleParameter("days", "Gün sayısı", 7, "gün"),
        RuleParameter("percent", "Değişim eşiği", 3.0, "%"),
    )

    def evaluate(
        self, history: Sequence[WeightPoint], params: Mapping[str, float], now: datetime
    ) -> list[Alert]:
        if not history:
            return []
        latest = history[-1]
        window = points_since(history, latest.measured_at - timedelta(days=params["days"]))
        if len(window) < 2:
            return []
        baseline = window[0].weight_kg
        change_kg = latest.weight_kg - baseline
        change_percent = change_kg / baseline * 100
        if abs(change_percent) <= params["percent"]:
            return []
        direction = "artış" if change_kg > 0 else "azalış"
        return [
            Alert(
                rule_code=self.code,
                severity=AlertSeverity.WARNING,
                title=self.title,
                message=(
                    f"Son {params['days']:g} günde %{format_decimal_tr(abs(change_percent))} {direction} "
                    f"({format_decimal_tr(change_kg, signed=True)} kg)."
                ),
            )
        ]
