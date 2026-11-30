from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from akilli_tarti.domain.models import Profile


class ProfileRepository:
    """Yalnızca verilen hesabın profillerine erişir."""

    def __init__(self, session: Session, account_id: int) -> None:
        self._session = session
        self._account_id = account_id

    def _scoped(self) -> Select[tuple[Profile]]:
        return select(Profile).where(Profile.account_id == self._account_id)

    def list_all(self) -> list[Profile]:
        return list(self._session.scalars(self._scoped().order_by(Profile.id)))

    def get(self, profile_id: int) -> Profile | None:
        return self._session.scalar(self._scoped().where(Profile.id == profile_id))

    def get_many(self, profile_ids: list[int]) -> list[Profile]:
        stmt = self._scoped().where(Profile.id.in_(profile_ids)).order_by(Profile.id)
        return list(self._session.scalars(stmt))

    def nickname_taken(self, nickname: str, exclude_id: int | None = None) -> bool:
        stmt = self._scoped().where(Profile.nickname == nickname)
        if exclude_id is not None:
            stmt = stmt.where(Profile.id != exclude_id)
        return self._session.scalar(stmt) is not None

    def add(self, profile: Profile) -> Profile:
        profile.account_id = self._account_id
        self._session.add(profile)
        self._session.flush()
        return profile

    def delete(self, profile: Profile) -> None:
        self._session.delete(profile)
