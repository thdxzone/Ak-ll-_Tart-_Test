from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from akilli_tarti.container import AppContainer
from akilli_tarti.domain.models import Profile
from akilli_tarti.repositories.profile_repo import ProfileRepository
from akilli_tarti.services.insights import InsightContext
from akilli_tarti.services.measurement_views import DateRange


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


ContainerDep = Annotated[AppContainer, Depends(get_container)]


def get_session(container: ContainerDep) -> Iterator[Session]:
    with container.session_factory() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_insight_context(container: ContainerDep) -> InsightContext:
    return InsightContext(
        calculator=container.calculator,
        rules=container.alert_rules,
        settings=container.settings_store.get(),
        now=datetime.now(),
    )


InsightDep = Annotated[InsightContext, Depends(get_insight_context)]


def get_date_range(start: date | None = None, end: date | None = None) -> DateRange:
    if start and end and start > end:
        raise HTTPException(422, "Başlangıç tarihi bitişten sonra olamaz")
    return DateRange(start, end)


DateRangeDep = Annotated[DateRange, Depends(get_date_range)]
TagsQuery = Annotated[list[str], Query(default_factory=list)]


def require_profile(session: Session, profile_id: int) -> Profile:
    profile = ProfileRepository(session).get(profile_id)
    if profile is None:
        raise HTTPException(404, "Profil bulunamadı")
    return profile
