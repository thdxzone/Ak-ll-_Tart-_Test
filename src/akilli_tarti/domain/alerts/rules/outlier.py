from collections.abc import Mapping, Sequence
from datetime import datetime
from statistics import fmean

from akilli_tarti.domain.alerts import Alert, AlertRule, AlertSeverity, RuleParameter, register_rule
from akilli_tarti.domain.analytics.points import WeightPoint
from akilli_tarti.domain.units import format_decimal_tr

_MIN_REFERENCE_COUNT = 3


@register_rule
class OutlierRule(AlertRule):
    code = "outlier"
    title = "Bu ölçümü doğrula"
    parameters = (
        RuleParameter("percent", "Ortalamadan sapma eşiği", 4.0, "%"),
        RuleParameter("window", "Karşılaştırılan önceki ölçüm sayısı", 5, "ölçüm"),
    )

    def evaluate(
        self, history: Sequence[WeightPoint], params: Mapping[str, float], now: datetime
    ) -> list[Alert]:
        if not history:
            return []
        latest = history[-1]
        if latest.is_verified:
            return []
        reference = history[-1 - int(params["window"]) : -1]
        if len(reference) < _MIN_REFERENCE_COUNT:
            return []
        average = fmean(point.weight_kg for point in reference)
        deviation_percent = (latest.weight_kg - average) / average * 100
        if abs(deviation_percent) <= params["percent"]:
            return []
        return [
            Alert(
                rule_code=self.code,
                severity=AlertSeverity.WARNING,
                title=self.title,
                message=(
                    f"Son ölçüm ({format_decimal_tr(latest.weight_kg)} kg) önceki ortalamadan "
                    f"%{format_decimal_tr(abs(deviation_percent))} sapıyor. "
                    "Hatalı ölçüm veya yanlış profil olabilir."
                ),
                measurement_id=latest.measurement_id,
            )
        ]
