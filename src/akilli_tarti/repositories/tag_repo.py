from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from akilli_tarti.domain.models import Measurement, Tag, measurement_tags


class TagRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def names_used_by_account(self, account_id: int) -> list[str]:
        stmt = (
            select(Tag.name)
            .join(measurement_tags, measurement_tags.c.tag_id == Tag.id)
            .join(Measurement, Measurement.id == measurement_tags.c.measurement_id)
            .where(Measurement.account_id == account_id)
            .distinct()
            .order_by(Tag.name)
        )
        return list(self._session.scalars(stmt))

    def get_or_create(self, names: Iterable[str]) -> list[Tag]:
        unique_names = list(dict.fromkeys(name.strip() for name in names if name.strip()))
        if not unique_names:
            return []
        existing = {
            tag.name: tag for tag in self._session.scalars(select(Tag).where(Tag.name.in_(unique_names)))
        }
        tags: list[Tag] = []
        for name in unique_names:
            tag = existing.get(name) or Tag(name=name)
            self._session.add(tag)
            tags.append(tag)
        self._session.flush()
        return tags
