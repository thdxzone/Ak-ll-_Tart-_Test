from sqlalchemy import select
from sqlalchemy.orm import Session

from akilli_tarti.domain.models import ScalePairing


class ScalePairingRepository:
    """Yalnızca verilen hesabın eşleştirdiği tartılara erişir."""

    def __init__(self, session: Session, account_id: int) -> None:
        self._session = session
        self._account_id = account_id

    def list_all(self) -> list[ScalePairing]:
        stmt = select(ScalePairing).where(ScalePairing.account_id == self._account_id).order_by(ScalePairing.paired_at)
        return list(self._session.scalars(stmt))

    def get(self, scale_mac: str) -> ScalePairing | None:
        stmt = select(ScalePairing).where(
            ScalePairing.account_id == self._account_id, ScalePairing.scale_mac == scale_mac
        )
        return self._session.scalar(stmt)

    def add(self, scale_mac: str, name: str) -> ScalePairing:
        pairing = ScalePairing(account_id=self._account_id, scale_mac=scale_mac, name=name)
        self._session.add(pairing)
        self._session.flush()
        return pairing

    def delete(self, pairing: ScalePairing) -> None:
        self._session.delete(pairing)
