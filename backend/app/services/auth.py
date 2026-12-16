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

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import APIAuthState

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
        """Check the account's capability. Routes also enforce per-case access."""
        return capability in self.capabilities


_REVIEW = ("upload", "review_documents", "view_case_ids", "copilot", "retry_analysis")
_PHYSICIAN = (*_REVIEW, "unmask", "decide")
ACCOUNTS = {
    "systemadmin": Principal("systemadmin", "systemadmin", ("manage_policies",)),
    "intake": Principal("intake", "intake", ("intake", "upload", "retry_analysis")),
    "nurse": Principal("nurse", "nurse", (*_REVIEW, "approve_clear")),
    "physician": Principal("physician", "physician", _PHYSICIAN),
    "second-physician": Principal("second-physician", "physician", _PHYSICIAN),
    "provider": Principal("provider", "provider", ("intake", "upload"), "provider-demo"),
    "other-provider": Principal("other-provider", "provider", ("intake", "upload"), "provider-other"),
}


def demo_accounts_enabled() -> bool:
    return os.getenv("POLICYLENS_DEMO_ACCOUNTS") == "1"


def demo_fax_preview_enabled() -> bool:
    return demo_accounts_enabled() and os.getenv("POLICYLENS_DEMO_FAX_PREVIEW") == "1"


def _key() -> bytes:
    configuration = os.getenv("POLICYLENS_SESSION_SECRET")
    if configuration and len(configuration.encode("utf-8")) >= 32:
        return configuration.encode("utf-8")
    return _PROCESS_KEY


def queue_context_signature(cookie: str, payload: str) -> str:
    """Bind a short-lived query to its login without exposing that login to the model."""
    message = f"queue-v1\0{cookie}\0{payload}".encode()
    return hmac.new(_key(), message, hashlib.sha256).hexdigest()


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


def _verified_claims(cookie: str) -> dict | None:
    """Verify the signature before decoding the account and expiry claims."""
    payload, signature = cookie.split(".", 1)
    expected = hmac.new(_key(), payload.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return None
    return json.loads(base64.b64decode(payload, altchars=b"-_", validate=True))


def authenticate(db: Session, cookie: str | None) -> Principal | None:
    """Resolve permissions from the server and check expiration and revocation."""
    if not demo_accounts_enabled() or not cookie or len(cookie) > 1024:
        return None
    try:
        claims = _verified_claims(cookie)
        if claims is None:
            return None
        account = claims["account"]
        principal = ACCOUNTS[account]
        if type(claims["exp"]) is not int or claims["exp"] <= int(time.time()):
            return None
        # Signing out changes the account generation even before the cookie expires.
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
