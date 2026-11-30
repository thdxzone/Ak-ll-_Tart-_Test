from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import ClassVar, TypeVar

from akilli_tarti.domain.analytics.points import WeightPoint
from akilli_tarti.domain.plugins import import_submodules


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"


@dataclass(frozen=True)
class RuleParameter:
    key: str
    label: str
    default: float
    unit: str = ""


@dataclass(frozen=True)
class Alert:
    rule_code: str
    severity: AlertSeverity
    title: str
    message: str
    measurement_id: int | None = None


class AlertRule(ABC):
    """Yeni kural: `rules/` altına bu sınıftan türeyen ve @register_rule ile işaretli bir sınıf ekle."""

    code: ClassVar[str]
    title: ClassVar[str]
    parameters: ClassVar[tuple[RuleParameter, ...]] = ()

    @abstractmethod
    def evaluate(
        self, history: Sequence[WeightPoint], params: Mapping[str, float], now: datetime
    ) -> list[Alert]:
        """`history` ölçüm zamanına göre artan sıralıdır."""

    def resolve_parameters(self, overrides: Mapping[str, float]) -> dict[str, float]:
        return {param.key: float(overrides.get(param.key, param.default)) for param in self.parameters}


RuleType = TypeVar("RuleType", bound=type[AlertRule])
_RULES: dict[str, type[AlertRule]] = {}


def register_rule(cls: RuleType) -> RuleType:
    _RULES[cls.code] = cls
    return cls


def load_rules() -> list[AlertRule]:
    import_submodules(f"{__name__}.rules")
    return [rule_class() for rule_class in _RULES.values()]


def evaluate_rules(
    rules: Sequence[AlertRule],
    history: Sequence[WeightPoint],
    parameter_overrides: Mapping[str, Mapping[str, float]],
    disabled_codes: set[str],
    now: datetime,
) -> list[Alert]:
    alerts: list[Alert] = []
    for rule in rules:
        if rule.code in disabled_codes:
            continue
        params = rule.resolve_parameters(parameter_overrides.get(rule.code, {}))
        alerts.extend(rule.evaluate(history, params, now))
    return alerts
