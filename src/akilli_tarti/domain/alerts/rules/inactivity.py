from collections.abc import Mapping, Sequence
from datetime import datetime

from akilli_tarti.domain.alerts import Alert, AlertRule, AlertSeverity, RuleParameter, register_rule
from akilli_tarti.domain.analytics.points import WeightPoint


@register_rule
class InactivityRule(AlertRule):
    code = "inactivity"
    title = "Ölçüm yapılmadı"
    parameters = (RuleParameter("days", "Ölçümsüz gün sayısı", 7, "gün"),)

    def evaluate(
        self, history: Sequence[WeightPoint], params: Mapping[str, float], now: datetime
    ) -> list[Alert]:
        if not history:
            return []
        idle_days = (now - history[-1].measured_at).days
        if idle_days < params["days"]:
            return []
        return [
            Alert(
                rule_code=self.code,
                severity=AlertSeverity.INFO,
                title=self.title,
                message=f"{idle_days} gündür ölçüm yapılmadı.",
            )
        ]
