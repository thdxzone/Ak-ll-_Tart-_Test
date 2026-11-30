from sqlalchemy import select
from sqlalchemy.orm import Session

from akilli_tarti.domain.models import Profile


class ProfileRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_all(self) -> list[Profile]:
        return list(self._session.scalars(select(Profile).order_by(Profile.id)))

    def get(self, profile_id: int) -> Profile | None:
        return self._session.get(Profile, profile_id)

    def get_many(self, profile_ids: list[int]) -> list[Profile]:
        stmt = select(Profile).where(Profile.id.in_(profile_ids)).order_by(Profile.id)
        return list(self._session.scalars(stmt))

    def nickname_taken(self, nickname: str, exclude_id: int | None = None) -> bool:
        stmt = select(Profile.id).where(Profile.nickname == nickname)
        if exclude_id is not None:
            stmt = stmt.where(Profile.id != exclude_id)
        return self._session.scalar(stmt) is not None

    def add(self, profile: Profile) -> Profile:
        self._session.add(profile)
        self._session.flush()
        return profile

    def delete(self, profile: Profile) -> None:
        self._session.delete(profile)
