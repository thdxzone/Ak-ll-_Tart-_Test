from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from akilli_tarti.container import AppContainer
from akilli_tarti.domain.models import Account, Profile
from akilli_tarti.repositories.account_repo import AccountRepository
from akilli_tarti.repositories.profile_repo import ProfileRepository
from akilli_tarti.services.auth import read_api_token
from akilli_tarti.services.insights import InsightContext
from akilli_tarti.services.measurement_views import DateRange

SESSION_ACCOUNT_KEY = "account_id"


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


ContainerDep = Annotated[AppContainer, Depends(get_container)]


def get_session(container: ContainerDep) -> Iterator[Session]:
    with container.session_factory() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_account(request: Request, session: SessionDep, container: ContainerDep) -> Account:
    account_id = _bearer_account_id(request, container) or request.session.get(SESSION_ACCOUNT_KEY)
    account = AccountRepository(session).get(account_id) if account_id else None
    if account is None:
        request.session.clear()
        raise HTTPException(401, "Devam etmek için giriş yapın")
    return account


AccountDep = Annotated[Account, Depends(get_account)]


def _bearer_account_id(request: Request, container: AppContainer) -> int | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return read_api_token(container.secret_key, token, container.token_max_age_seconds)


def get_insight_context(container: ContainerDep, account: AccountDep) -> InsightContext:
    return InsightContext(
        account_id=account.id,
        calculator=container.calculator,
        rules=container.alert_rules,
        settings=container.settings_store.account(account.id),
        now=datetime.now(),
    )


InsightDep = Annotated[InsightContext, Depends(get_insight_context)]


def get_date_range(start: date | None = None, end: date | None = None) -> DateRange:
    if start and end and start > end:
        raise HTTPException(422, "Başlangıç tarihi bitişten sonra olamaz")
    return DateRange(start, end)


DateRangeDep = Annotated[DateRange, Depends(get_date_range)]
TagsQuery = Annotated[list[str], Query(default_factory=list)]


def require_profile(session: Session, account_id: int, profile_id: int) -> Profile:
    profile = ProfileRepository(session, account_id).get(profile_id)
    if profile is None:
        raise HTTPException(404, "Profil bulunamadı")
    return profile
