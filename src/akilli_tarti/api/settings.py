from dataclasses import dataclass

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from akilli_tarti.api.deps import ContainerDep
from akilli_tarti.api.schemas import SettingsPatch
from akilli_tarti.domain.alerts import RuleParameter
from akilli_tarti.services.ingest import SeenScale
from akilli_tarti.services.settings_store import DISPLAY_UNIT_KG_FACTORS, AppSettings

router = APIRouter(prefix="/api", tags=["ayarlar"])


@dataclass(frozen=True)
class SettingsView:
    settings: AppSettings
    kg_per_display_unit: dict[str, float]
    scale_source: str
    body_composition_method: str


@dataclass(frozen=True)
class AlertRuleView:
    code: str
    title: str
    enabled: bool
    parameters: list[RuleParameter]
    values: dict[str, float]


@router.get("/settings")
def get_settings_view(container: ContainerDep) -> SettingsView:
    return _settings_view(container.settings_store.get(), container)


@router.patch("/settings")
def update_settings(payload: SettingsPatch, container: ContainerDep) -> SettingsView:
    try:
        updated = container.settings_store.update(payload.model_dump(exclude_unset=True))
    except ValidationError as error:
        raise HTTPException(422, _first_error(error)) from None
    return _settings_view(updated, container)


@router.get("/alert-rules")
def list_alert_rules(container: ContainerDep) -> list[AlertRuleView]:
    settings = container.settings_store.get()
    return [
        AlertRuleView(
            code=rule.code,
            title=rule.title,
            enabled=rule.code not in settings.disabled_alert_rules,
            parameters=list(rule.parameters),
            values=rule.resolve_parameters(settings.alert_parameters.get(rule.code, {})),
        )
        for rule in container.alert_rules
    ]


@router.get("/scales/seen")
def list_seen_scales(container: ContainerDep) -> list[SeenScale]:
    return container.ingest.seen_scales()


def _settings_view(settings: AppSettings, container: ContainerDep) -> SettingsView:
    return SettingsView(
        settings=settings,
        kg_per_display_unit=DISPLAY_UNIT_KG_FACTORS,
        scale_source=container.ingest.source_name,
        body_composition_method=container.calculator.name,
    )


def _first_error(error: ValidationError) -> str:
    first = error.errors()[0]
    return str(first.get("msg", "Geçersiz ayar")).removeprefix("Value error, ")
