from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, and_, delete, func, select
from sqlalchemy.orm import Session

from akilli_tarti.domain.models import Measurement, Tag


@dataclass(frozen=True)
class MeasurementCriteria:
    profile_ids: tuple[int, ...] = ()
    unassigned_only: bool = False
    start: datetime | None = None
    end: datetime | None = None
    tags: tuple[str, ...] = ()


class MeasurementRepository:
    """Yalnızca verilen hesabın ölçümlerine erişir."""

    def __init__(self, session: Session, account_id: int) -> None:
        self._session = session
        self._account_id = account_id

    def _scoped(self) -> Select[tuple[Measurement]]:
        return select(Measurement).where(Measurement.account_id == self._account_id)

    def add(self, measurement: Measurement) -> Measurement:
        measurement.account_id = self._account_id
        self._session.add(measurement)
        self._session.flush()
        return measurement

    def get(self, measurement_id: int) -> Measurement | None:
        return self._session.scalar(self._scoped().where(Measurement.id == measurement_id))

    def delete(self, measurement: Measurement) -> None:
        self._session.delete(measurement)

    def delete_for_profile(self, profile_id: int) -> None:
        self._session.execute(
            delete(Measurement).where(
                Measurement.account_id == self._account_id, Measurement.profile_id == profile_id
            )
        )

    def find(self, criteria: MeasurementCriteria) -> list[Measurement]:
        stmt = self._scoped().order_by(Measurement.measured_at, Measurement.id)
        if criteria.unassigned_only:
            stmt = stmt.where(Measurement.profile_id.is_(None))
        elif criteria.profile_ids:
            stmt = stmt.where(Measurement.profile_id.in_(criteria.profile_ids))
        if criteria.start is not None:
            stmt = stmt.where(Measurement.measured_at >= criteria.start)
        if criteria.end is not None:
            stmt = stmt.where(Measurement.measured_at < criteria.end)
        if criteria.tags:
            stmt = stmt.where(Measurement.tags.any(Tag.name.in_(criteria.tags)))
        return list(self._session.scalars(stmt))

    def latest_by_profile(self) -> dict[int, Measurement]:
        latest = (
            select(Measurement.profile_id, func.max(Measurement.measured_at).label("measured_at"))
            .where(Measurement.account_id == self._account_id, Measurement.profile_id.is_not(None))
            .group_by(Measurement.profile_id)
            .subquery()
        )
        stmt = self._scoped().join(
            latest,
            and_(
                Measurement.profile_id == latest.c.profile_id,
                Measurement.measured_at == latest.c.measured_at,
            ),
        )
        return {m.profile_id: m for m in self._session.scalars(stmt) if m.profile_id is not None}


def recent_packet_keys(session: Session, since: datetime) -> list[tuple[str, int, datetime]]:
    """Tekrar kontrolü tüm tartılar için ortaktır; hesaptan bağımsız okunur."""
    stmt = select(Measurement.scale_mac, Measurement.sequence_no, Measurement.measured_at).where(
        Measurement.measured_at >= since
    )
    return [(row.scale_mac, row.sequence_no, row.measured_at) for row in session.execute(stmt)]
