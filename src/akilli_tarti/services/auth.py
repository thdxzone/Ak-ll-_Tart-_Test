import hashlib
import hmac
import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from itsdangerous import BadSignature, URLSafeTimedSerializer

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_BYTES = 16

_TOKEN_SALT = "akilli-tarti-api-token"

MAX_FAILED_ATTEMPTS = 5
LOCKOUT = timedelta(minutes=5)


def normalize_login_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = _scrypt(pin, salt)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        algorithm, n, r, p, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if algorithm != "scrypt":
        return False
    candidate = _scrypt(pin, bytes.fromhex(salt_hex), int(n), int(r), int(p))
    return hmac.compare_digest(candidate, bytes.fromhex(digest_hex))


def issue_api_token(secret_key: str, account_id: int) -> str:
    """Mobil uygulama için imzalı, süreli erişim anahtarı."""
    return URLSafeTimedSerializer(secret_key, salt=_TOKEN_SALT).dumps({"account_id": account_id})


def read_api_token(secret_key: str, token: str, max_age_seconds: int) -> int | None:
    try:
        payload = URLSafeTimedSerializer(secret_key, salt=_TOKEN_SALT).loads(token, max_age=max_age_seconds)
    except BadSignature:
        return None
    account_id = payload.get("account_id") if isinstance(payload, dict) else None
    return account_id if isinstance(account_id, int) else None


def _scrypt(pin: str, salt: bytes, n: int = _SCRYPT_N, r: int = _SCRYPT_R, p: int = _SCRYPT_P) -> bytes:
    return hashlib.scrypt(pin.encode(), salt=salt, n=n, r=r, p=p, dklen=32)


@dataclass
class _Attempts:
    failures: int = 0
    locked_until: datetime | None = None


@dataclass
class LoginThrottle:
    """PIN tahminini yavaşlatır: art arda hatalı girişte hesabı kısa süre kilitler."""

    _attempts: dict[str, _Attempts] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def locked_until(self, login_name: str, now: datetime) -> datetime | None:
        with self._lock:
            attempts = self._attempts.get(login_name)
            if attempts and attempts.locked_until and attempts.locked_until > now:
                return attempts.locked_until
            return None

    def record_failure(self, login_name: str, now: datetime) -> None:
        with self._lock:
            attempts = self._attempts.setdefault(login_name, _Attempts())
            attempts.failures += 1
            if attempts.failures >= MAX_FAILED_ATTEMPTS:
                attempts.locked_until = now + LOCKOUT
                attempts.failures = 0

    def record_success(self, login_name: str) -> None:
        with self._lock:
            self._attempts.pop(login_name, None)
