"""Server-side authorization for explicitly enabled, synthetic-only sessions."""

import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass

from sqlalchemy import Boolean, Integer, String, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base

COOKIE_NAME = "policylens_session"
SESSION_SECONDS = 8 * 60 * 60
_PROCESS_KEY = secrets.token_bytes(32)


@dataclass(frozen=True)
class Principal:
    account: str
    role: str
    capabilities: tuple[str, ...]
    provider_id: str | None = None

    def permits(self, capability: str) -> bool:
        return capability in self.capabilities


_REVIEW = ("upload", "review_documents", "copilot", "retry_analysis")
_PHYSICIAN = (*_REVIEW, "unmask", "decide")
ACCOUNTS = {
    "systemadmin": Principal("systemadmin", "systemadmin", ("manage_policies",)),
    "intake": Principal("intake", "intake", ("intake", "upload", "retry_analysis")),
    "nurse": Principal("nurse", "nurse", _REVIEW),
    "physician": Principal("physician", "physician", _PHYSICIAN),
    "second-physician": Principal("second-physician", "physician", _PHYSICIAN),
    "provider": Principal("provider", "provider", ("intake", "upload"), "provider-demo"),
    "other-provider": Principal("other-provider", "provider", ("intake", "upload"), "provider-other"),
}


class APIAuthState(Base):
    __tablename__ = "api_auth_state"

    account: Mapped[str] = mapped_column(String(64), primary_key=True)
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    disabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


def demo_accounts_enabled() -> bool:
    return os.getenv("POLICYLENS_DEMO_ACCOUNTS") == "1"


def demo_fax_preview_enabled() -> bool:
    return demo_accounts_enabled() and os.getenv("POLICYLENS_DEMO_FAX_PREVIEW") == "1"


def _key() -> bytes:
    configuration = os.getenv("POLICYLENS_SESSION_SECRET")
    if configuration and len(configuration.encode("utf-8")) >= 32:
        return configuration.encode("utf-8")
    return _PROCESS_KEY


def _state(db: Session, account: str) -> APIAuthState:
    row = db.scalar(select(APIAuthState).where(APIAuthState.account == account).with_for_update())
    if row is not None:
        return row
    try:
        with db.begin_nested():
            row = APIAuthState(account=account, generation=1, disabled=False)
            db.add(row)
            db.flush()
    except IntegrityError:
        row = db.scalars(select(APIAuthState).where(APIAuthState.account == account).with_for_update()).one()
    return row


def start_session(db: Session, account: str) -> tuple[Principal, str] | None:
    principal = ACCOUNTS.get(account)
    if not demo_accounts_enabled() or principal is None:
        return None
    state = _state(db, account)
    if state.disabled:
        return None
    payload = {
        "account": account,
        "generation": state.generation,
        "exp": int(time.time()) + SESSION_SECONDS,
        "nonce": secrets.token_hex(16),
    }
    encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(_key(), encoded, hashlib.sha256).hexdigest()
    return principal, f"{encoded.decode()}.{signature}"


def authenticate(db: Session, cookie: str | None) -> Principal | None:
    if not demo_accounts_enabled() or not cookie or len(cookie) > 1024:
        return None
    try:
        payload, signature = cookie.split(".", 1)
        expected = hmac.new(_key(), payload.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            return None
        claims = json.loads(base64.b64decode(payload, altchars=b"-_", validate=True))
        account = claims["account"]
        principal = ACCOUNTS[account]
        if type(claims["exp"]) is not int or claims["exp"] <= int(time.time()):
            return None
        state = db.get(APIAuthState, account)
        if state is None or state.disabled or state.generation != claims["generation"]:
            return None
    except (binascii.Error, UnicodeError, ValueError, KeyError, TypeError):
        return None
    return principal


def end_sessions(db: Session, account: str) -> None:
    """Invalidate outstanding sessions for this synthetic demo account."""
    _state(db, account).generation += 1


def revoke_account(db: Session, account: str) -> None:
    """Disable the synthetic account and invalidate every authenticated session."""
    if account not in ACCOUNTS:
        raise ValueError("unknown_account")
    row = _state(db, account)
    row.disabled = True
    row.generation += 1
