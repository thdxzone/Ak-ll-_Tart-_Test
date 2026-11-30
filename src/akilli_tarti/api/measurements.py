from fastapi import APIRouter, HTTPException, Response
from sqlalchemy.orm import Session

from akilli_tarti.api.deps import AccountDep, ContainerDep, DateRangeDep, SessionDep, TagsQuery, require_profile
from akilli_tarti.api.schemas import MeasurementPatch
from akilli_tarti.domain.body_composition import BodyCompositionCalculator
from akilli_tarti.domain.models import Measurement
from akilli_tarti.repositories.measurement_repo import MeasurementCriteria, MeasurementRepository
from akilli_tarti.repositories.profile_repo import ProfileRepository
from akilli_tarti.repositories.tag_repo import TagRepository
from akilli_tarti.services.measurement_views import DateRange, MeasurementView, to_view

router = APIRouter(prefix="/api", tags=["ölçümler"])


@router.get("/measurements")
def list_measurements(
    session: SessionDep,
    account: AccountDep,
    container: ContainerDep,
    date_range: DateRangeDep,
    tags: TagsQuery,
    profile_id: int | None = None,
    unassigned: bool = False,
) -> list[MeasurementView]:
    criteria = build_criteria(date_range, tags, profile_id, unassigned)
    return load_views(session, account.id, criteria, container.calculator)


@router.patch("/measurements/{measurement_id}")
def update_measurement(
    measurement_id: int,
    payload: MeasurementPatch,
    session: SessionDep,
    account: AccountDep,
    container: ContainerDep,
) -> MeasurementView:
    measurement = _require_measurement(session, account.id, measurement_id)
    changes = payload.model_dump(exclude_unset=True)
    if "profile_id" in changes and changes["profile_id"] != measurement.profile_id:
        if changes["profile_id"] is not None:
            require_profile(session, account.id, changes["profile_id"])
        measurement.profile_id = changes["profile_id"]
        measurement.is_verified = False
    if "note" in changes:
        measurement.note = (changes["note"] or "").strip()
    if "tags" in changes:
        measurement.tags = TagRepository(session).get_or_create(changes["tags"] or [])
    if "is_verified" in changes:
        measurement.is_verified = bool(changes["is_verified"])
    session.commit()
    profiles = ProfileRepository(session, account.id)
    profile = profiles.get(measurement.profile_id) if measurement.profile_id else None
    return to_view(measurement, profile, container.calculator)


@router.delete("/measurements/{measurement_id}", status_code=204)
def delete_measurement(measurement_id: int, session: SessionDep, account: AccountDep) -> Response:
    measurement = _require_measurement(session, account.id, measurement_id)
    MeasurementRepository(session, account.id).delete(measurement)
    session.commit()
    return Response(status_code=204)


@router.get("/tags")
def list_tags(session: SessionDep, account: AccountDep) -> list[str]:
    return TagRepository(session).names_used_by_account(account.id)


def build_criteria(
    date_range: DateRange, tags: list[str], profile_id: int | None, unassigned: bool
) -> MeasurementCriteria:
    return MeasurementCriteria(
        profile_ids=(profile_id,) if profile_id is not None else (),
        unassigned_only=unassigned,
        start=date_range.start_at,
        end=date_range.end_before,
        tags=tuple(tags),
    )


def load_views(
    session: Session, account_id: int, criteria: MeasurementCriteria, calculator: BodyCompositionCalculator
) -> list[MeasurementView]:
    profiles = {profile.id: profile for profile in ProfileRepository(session, account_id).list_all()}
    return [
        to_view(m, profiles.get(m.profile_id) if m.profile_id else None, calculator)
        for m in MeasurementRepository(session, account_id).find(criteria)
    ]


def _require_measurement(session: Session, account_id: int, measurement_id: int) -> Measurement:
    measurement = MeasurementRepository(session, account_id).get(measurement_id)
    if measurement is None:
        raise HTTPException(404, "Ölçüm bulunamadı")
    return measurement
