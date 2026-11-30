from dataclasses import replace
from datetime import date

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy.orm import Session

from akilli_tarti.api.deps import AccountDep, ContainerDep, InsightDep, SessionDep, require_profile
from akilli_tarti.api.schemas import ActiveProfileIn, GoalIn, ProfileIn
from akilli_tarti.domain.models import Goal, Profile
from akilli_tarti.repositories.measurement_repo import MeasurementCriteria, MeasurementRepository
from akilli_tarti.repositories.profile_repo import ProfileRepository
from akilli_tarti.services.insights import (
    InsightContext,
    ProfileCard,
    build_profile_card,
    build_profile_cards,
)

router = APIRouter(prefix="/api", tags=["profiller"])


@router.get("/profiles")
def list_profiles(session: SessionDep, ctx: InsightDep) -> list[ProfileCard]:
    return build_profile_cards(session, ctx)


@router.get("/profiles/{profile_id}")
def get_profile(profile_id: int, session: SessionDep, ctx: InsightDep) -> ProfileCard:
    return _card(session, require_profile(session, ctx.account_id, profile_id), ctx)


@router.post("/profiles", status_code=201)
def create_profile(
    payload: ProfileIn, session: SessionDep, ctx: InsightDep, container: ContainerDep
) -> ProfileCard:
    repo = ProfileRepository(session, ctx.account_id)
    _ensure_unique_nickname(repo, payload.nickname)
    profile = repo.add(Profile(**payload.model_dump()))
    session.commit()
    if ctx.settings.active_profile_id is None:
        updated = container.settings_store.update_account(ctx.account_id, {"active_profile_id": profile.id})
        ctx = replace(ctx, settings=updated)
    return _card(session, profile, ctx)


@router.put("/profiles/{profile_id}")
def update_profile(profile_id: int, payload: ProfileIn, session: SessionDep, ctx: InsightDep) -> ProfileCard:
    profile = require_profile(session, ctx.account_id, profile_id)
    _ensure_unique_nickname(ProfileRepository(session, ctx.account_id), payload.nickname, exclude_id=profile_id)
    for field, value in payload.model_dump().items():
        setattr(profile, field, value)
    session.commit()
    return _card(session, profile, ctx)


@router.delete("/profiles/{profile_id}", status_code=204)
def delete_profile(
    profile_id: int,
    session: SessionDep,
    account: AccountDep,
    container: ContainerDep,
    delete_measurements: bool = False,
) -> Response:
    profile = require_profile(session, account.id, profile_id)
    if delete_measurements:
        MeasurementRepository(session, account.id).delete_for_profile(profile_id)
    ProfileRepository(session, account.id).delete(profile)
    session.commit()
    if container.settings_store.account(account.id).active_profile_id == profile_id:
        container.settings_store.update_account(account.id, {"active_profile_id": None})
    return Response(status_code=204)


@router.put("/profiles/{profile_id}/goal")
def set_goal(profile_id: int, payload: GoalIn, session: SessionDep, ctx: InsightDep) -> ProfileCard:
    profile = require_profile(session, ctx.account_id, profile_id)
    goal = profile.goal or Goal(profile_id=profile.id)
    is_restart = profile.goal is None or goal.direction != payload.direction
    goal.direction = payload.direction
    goal.target_kg = payload.target_kg
    goal.target_date = payload.target_date
    if is_restart:
        latest = MeasurementRepository(session, ctx.account_id).latest_by_profile().get(profile.id)
        goal.start_kg = latest.weight_kg if latest else None
        goal.start_date = date.today()
    profile.goal = goal
    session.commit()
    return _card(session, profile, ctx)


@router.delete("/profiles/{profile_id}/goal", status_code=204)
def delete_goal(profile_id: int, session: SessionDep, account: AccountDep) -> Response:
    profile = require_profile(session, account.id, profile_id)
    if profile.goal is not None:
        session.delete(profile.goal)
        session.commit()
    return Response(status_code=204)


@router.put("/active-profile")
def set_active_profile(
    payload: ActiveProfileIn, session: SessionDep, account: AccountDep, container: ContainerDep
) -> dict:
    if payload.profile_id is not None:
        require_profile(session, account.id, payload.profile_id)
    settings = container.settings_store.update_account(account.id, {"active_profile_id": payload.profile_id})
    return {"active_profile_id": settings.active_profile_id}


def _ensure_unique_nickname(repo: ProfileRepository, nickname: str, exclude_id: int | None = None) -> None:
    if repo.nickname_taken(nickname, exclude_id):
        raise HTTPException(409, f"'{nickname}' adında bir profil zaten var")


def _card(session: Session, profile: Profile, ctx: InsightContext) -> ProfileCard:
    criteria = MeasurementCriteria(profile_ids=(profile.id,))
    measurements = MeasurementRepository(session, ctx.account_id).find(criteria)
    return build_profile_card(profile, measurements, ctx)
