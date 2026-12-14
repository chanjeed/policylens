"""Shared FastAPI session checks and audit records."""

from typing import Annotated, NoReturn

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.services.audit import audit
from app.services.auth import COOKIE_NAME, Principal, authenticate
from app.database.session import get_session


Database = Annotated[Session, Depends(get_session)]


def record(
    db: Session, principal: Principal | None, action: str, outcome: str, *,
    case_id: str | None = None, details: dict | None = None,
) -> None:
    audit(db, actor_id=principal.account if principal else "anonymous",
          actor_role=principal.role if principal else "anonymous", action=action,
          case_id=case_id, outcome=outcome, details=details)
    db.commit()


def deny(
    db: Session, principal: Principal | None, action: str, code: str, *,
    status: int = 403, case_id: str | None = None,
) -> NoReturn:
    db.rollback()
    record(db, principal, action, "denied", case_id=case_id, details={"code": code})
    raise HTTPException(status, code)


def session_principal(request: Request, db: Database) -> Principal:
    principal = authenticate(db, request.cookies.get(COOKIE_NAME))
    if principal is None:
        deny(db, None, "authentication", "session_required", status=401)
    return principal


Authenticated = Annotated[Principal, Depends(session_principal)]
