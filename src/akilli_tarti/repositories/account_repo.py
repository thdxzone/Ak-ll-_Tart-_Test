from sqlalchemy import select
from sqlalchemy.orm import Session

from akilli_tarti.domain.models import Account


class AccountRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, account_id: int) -> Account | None:
        return self._session.get(Account, account_id)

    def get_by_login_name(self, login_name: str) -> Account | None:
        return self._session.scalar(select(Account).where(Account.login_name == login_name))

    def add(self, account: Account) -> Account:
        self._session.add(account)
        self._session.flush()
        return account
