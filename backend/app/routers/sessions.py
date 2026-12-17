"""API health checks and demonstration sessions."""

import os

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from app.dependencies.access import Authenticated, Database, deny, record
from app.services.auth import (
    COOKIE_NAME, SESSION_SECONDS, Principal, active_users, authenticate, demo_accounts_enabled, end_sessions, start_session,
)
from app.schemas import SessionRequest


router = APIRouter()


def _profile(principal: Principal) -> dict:
    return {"account": principal.account, "role": principal.role, "capabilities": principal.capabilities}


@router.get("/health", include_in_schema=False)
@router.get("/api/health")
def health(db: Database) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "demo_accounts": demo_accounts_enabled()}


@router.get("/api/demo-usernames")
def demo_usernames(db: Database) -> list[str]:
    if not demo_accounts_enabled():
        return []
    return [user.username for user in active_users(db)]


@router.get("/api/demo-accounts")
def demo_accounts(db: Database, _principal: Authenticated) -> list[dict[str, str]]:
    if not demo_accounts_enabled():
        return []
    return [{"id": user.account, "label": user.label} for user in active_users(db)]


@router.post("/api/session")
def login(body: SessionRequest, request: Request, response: Response, db: Database) -> dict:
    password = body.password.get_secret_value() if body.password is not None else None
    session = start_session(db, body.username, password)
    if session is None:
        deny(db, None, "login", "account_unavailable", status=401)
    principal, token = session
    record(db, principal, "login", "allowed")
    response.set_cookie(
        COOKIE_NAME, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
        secure=request.url.scheme == "https" or os.getenv("POLICYLENS_SECURE_COOKIE") == "1",
    )
    return _profile(principal)


@router.get("/api/session")
def current_session(principal: Authenticated) -> dict:
    return _profile(principal)


@router.delete("/api/session")
def logout(request: Request, response: Response, db: Database) -> dict:
    principal = authenticate(db, request.cookies.get(COOKIE_NAME))
    if principal is not None:
        end_sessions(db, principal.account)
        record(db, principal, "logout", "allowed")
    response.delete_cookie(COOKIE_NAME)
    return {"signed_out": True}
