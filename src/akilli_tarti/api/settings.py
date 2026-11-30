from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from akilli_tarti.api.deps import AccountDep, ContainerDep
from akilli_tarti.api.schemas import SettingsPatch
from akilli_tarti.container import AppContainer
from akilli_tarti.domain.alerts import RuleParameter
from akilli_tarti.services.ingest import SeenScale
from akilli_tarti.services.settings_store import (
    ACCOUNT_FIELDS,
    DISPLAY_UNIT_KG_FACTORS,
    SERVER_FIELDS,
)

router = APIRouter(prefix="/api", tags=["ayarlar"])


@dataclass(frozen=True)
class SettingsView:
    settings: dict[str, Any]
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
def get_settings_view(account: AccountDep, container: ContainerDep) -> SettingsView:
    return _settings_view(account.id, container)


@router.patch("/settings")
def update_settings(payload: SettingsPatch, account: AccountDep, container: ContainerDep) -> SettingsView:
    changes = payload.model_dump(exclude_unset=True)
    store = container.settings_store
    try:
        if server_changes := {k: v for k, v in changes.items() if k in SERVER_FIELDS}:
            store.update_server(server_changes)
        if account_changes := {k: v for k, v in changes.items() if k in ACCOUNT_FIELDS}:
            store.update_account(account.id, account_changes)
    except ValidationError as error:
        raise HTTPException(422, _first_error(error)) from None
    return _settings_view(account.id, container)


@router.get("/alert-rules")
def list_alert_rules(account: AccountDep, container: ContainerDep) -> list[AlertRuleView]:
    settings = container.settings_store.account(account.id)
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
def list_seen_scales(_account: AccountDep, container: ContainerDep) -> list[SeenScale]:
    return container.ingest.seen_scales()


def _settings_view(account_id: int, container: AppContainer) -> SettingsView:
    store = container.settings_store
    return SettingsView(
        settings={**store.account(account_id).model_dump(), **store.server().model_dump()},
        kg_per_display_unit=DISPLAY_UNIT_KG_FACTORS,
        scale_source=container.ingest.source_name,
        body_composition_method=container.calculator.name,
    )


def _first_error(error: ValidationError) -> str:
    first = error.errors()[0]
    return str(first.get("msg", "Geçersiz ayar")).removeprefix("Value error, ")
