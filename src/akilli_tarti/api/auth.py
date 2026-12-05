from dataclasses import dataclass
from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from akilli_tarti.api.deps import SESSION_ACCOUNT_KEY, AccountDep, ContainerDep, SessionDep
from akilli_tarti.container import AppContainer
from akilli_tarti.domain.enums import Gender
from akilli_tarti.domain.models import Account
from akilli_tarti.repositories.account_repo import AccountRepository
from akilli_tarti.services.accounts import LoginNameTakenError, Registration, register_account
from akilli_tarti.services.auth import issue_api_token, normalize_login_name, verify_pin

router = APIRouter(prefix="/api/auth", tags=["hesap"])

_PIN_PATTERN = r"^\d{4,6}$"


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=50)
    pin: str = Field(pattern=_PIN_PATTERN)
    birth_date: date
    weight_kg: float = Field(ge=20, le=350)
    height_cm: float | None = Field(default=None, ge=50, le=250)
    gender: Gender | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("İsim en az 2 karakter olmalı")
        return cleaned

    @field_validator("birth_date")
    @classmethod
    def _plausible_birth_date(cls, value: date) -> date:
        if not date(1900, 1, 1) <= value <= date.today():
            raise ValueError("Doğum tarihi geçersiz")
        return value


class LoginIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    pin: str = Field(min_length=1, max_length=6)


@dataclass(frozen=True)
class MeView:
    account_id: int
    display_name: str


@dataclass(frozen=True)
class AuthResult:
    account_id: int
    display_name: str
    token: str
    """Mobil uygulama için: sonraki isteklerde `Authorization: Bearer <token>` olarak gönderilir."""


@router.post("/register", status_code=201)
def register(payload: RegisterIn, request: Request, session: SessionDep, container: ContainerDep) -> AuthResult:
    registration = Registration(**payload.model_dump())
    try:
        registered = register_account(session, registration, datetime.now())
        session.commit()
    except LoginNameTakenError:
        session.rollback()
        raise HTTPException(409, "Bu isimle bir hesap zaten var. Soyadınızı da ekleyerek deneyin.") from None
    account = registered.account
    container.settings_store.update_account(account.id, {"active_profile_id": registered.profile.id})
    return _signed_in(request, container, account)


@router.post("/login")
def login(payload: LoginIn, request: Request, session: SessionDep, container: ContainerDep) -> AuthResult:
    login_name = normalize_login_name(payload.name)
    now = datetime.now()
    locked_until = container.login_throttle.locked_until(login_name, now)
    if locked_until is not None:
        minutes = max(1, round((locked_until - now).total_seconds() / 60))
        raise HTTPException(429, f"Çok fazla hatalı deneme. {minutes} dakika sonra tekrar deneyin.")
    account = AccountRepository(session).get_by_login_name(login_name)
    if account is None or not verify_pin(payload.pin, account.pin_hash):
        container.login_throttle.record_failure(login_name, now)
        raise HTTPException(401, "İsim veya PIN hatalı")
    container.login_throttle.record_success(login_name)
    return _signed_in(request, container, account)


@router.post("/logout", status_code=204)
async def logout(request: Request, container: ContainerDep) -> Response:
    account_id = request.session.get(SESSION_ACCOUNT_KEY)
    if account_id:
        await container.ingest.stop_session(account_id)
    request.session.clear()
    return Response(status_code=204)


@router.get("/me")
def me(account: AccountDep) -> MeView:
    return MeView(account.id, account.display_name)


def _signed_in(request: Request, container: AppContainer, account: Account) -> AuthResult:
    request.session[SESSION_ACCOUNT_KEY] = account.id
    token = issue_api_token(container.secret_key, account.id)
    return AuthResult(account.id, account.display_name, token)
