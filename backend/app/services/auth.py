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

from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, undefer

from app.database.models import APIAuthState, User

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
_CAPABILITIES = {
    "systemadmin": ("manage_policies",),
    "intake": ("intake", "upload", "retry_analysis"),
    "nurse": (*_REVIEW, "approve_clear"),
    "physician": _PHYSICIAN,
    "provider": ("intake", "upload"),
}


def _principal(user: User) -> Principal | None:
    capabilities = _CAPABILITIES.get(user.role)
    if not capabilities or (user.role == "provider" and not (user.provider_id or "").strip()):
        return None
    provider_id = user.provider_id if user.role == "provider" else None
    return Principal(user.account, user.role, capabilities, provider_id)


def get_principal(db: Session, account: str) -> Principal | None:
    user = db.get(User, account, populate_existing=True)
    return _principal(user) if user else None


def active_users(db: Session) -> list[User]:
    query = select(User).outerjoin(APIAuthState).where(
        APIAuthState.disabled.is_not(True)
    ).order_by(User.display_order, User.account)
    return [user for user in db.scalars(query) if _principal(user) is not None]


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


def hash_password(password: str) -> str:
    return Argon2id(
        salt=secrets.token_bytes(16), length=32, iterations=2, lanes=1, memory_cost=19456,
    ).derive_phc_encoded(password.encode("utf-8"))


_DUMMY_HASH = hash_password(secrets.token_urlsafe(32))


def start_session(db: Session, username: str, password: str | None = None) -> tuple[Principal, str] | None:
    """Allow username selection only for the explicitly enabled synthetic demo."""
    if not demo_accounts_enabled() or "\0" in username:
        return None
    query = select(User).where(User.username == username)
    if password is not None:
        query = query.options(undefer(User.password_hash))
    user = db.scalar(query)
    # Older clients that send credentials must still pass verification.
    if password is not None:
        encoded_hash = user.password_hash if user and user.password_hash.startswith("$argon2id$") else _DUMMY_HASH
        try:
            Argon2id.verify_phc_encoded(password.encode("utf-8"), encoded_hash)
        except (InvalidKey, ValueError):
            return None
        if encoded_hash == _DUMMY_HASH:
            return None
    if user is None:
        return None
    principal = _principal(user)
    if principal is None:
        return None
    account = user.account
    state = _state(db, account)
    if state.disabled:
        return None
    payload = {
        "auth_version": 2,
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
        if not isinstance(claims, dict) or claims.get("auth_version") != 2:
            return None
        account = claims["account"]
        if type(claims["exp"]) is not int or claims["exp"] <= int(time.time()):
            return None
        # Signing out changes the account generation even before the cookie expires.
        state = db.get(APIAuthState, account)
        if state is None or state.disabled or state.generation != claims["generation"]:
            return None
    except (binascii.Error, UnicodeError, ValueError, KeyError, TypeError):
        return None
    return get_principal(db, account)


def end_sessions(db: Session, account: str) -> None:
    """Invalidate outstanding sessions for this synthetic demo account."""
    _state(db, account).generation += 1


def revoke_account(db: Session, account: str) -> None:
    """Disable the synthetic account and invalidate every authenticated session."""
    if db.get(User, account) is None:
        raise ValueError("unknown_account")
    row = _state(db, account)
    row.disabled = True
    row.generation += 1
