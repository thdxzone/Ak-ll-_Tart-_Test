from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from akilli_tarti.api.deps import AccountDep, DateRangeDep, InsightDep, SessionDep, TagsQuery, require_profile
from akilli_tarti.services.insights import (
    CompareMode,
    CompareSeries,
    Dashboard,
    Notification,
    build_comparison,
    build_dashboard,
    build_notifications,
)

router = APIRouter(prefix="/api", tags=["analiz"])


@router.get("/analytics/{profile_id}")
def get_dashboard(
    profile_id: int, session: SessionDep, ctx: InsightDep, date_range: DateRangeDep, tags: TagsQuery
) -> Dashboard:
    profile = require_profile(session, ctx.account_id, profile_id)
    return build_dashboard(session, profile, date_range, tuple(tags), ctx)


@router.get("/compare")
def compare_profiles(
    session: SessionDep,
    account: AccountDep,
    date_range: DateRangeDep,
    profile_ids: Annotated[list[int], Query()],
    mode: CompareMode = CompareMode.ABSOLUTE,
) -> list[CompareSeries]:
    if not profile_ids:
        raise HTTPException(422, "En az bir profil seçin")
    return build_comparison(session, account.id, profile_ids, date_range, mode)


@router.get("/notifications")
def list_notifications(session: SessionDep, ctx: InsightDep) -> list[Notification]:
    return build_notifications(session, ctx)
