"""Record audit events in the caller's transaction."""

from sqlalchemy.orm import Session

from app.database.models import Audit


def audit(
    db: Session, *, actor_id: str, actor_role: str, action: str, outcome: str,
    case_id: str | None = None, details: dict | None = None,
) -> Audit:
    entry = Audit(
        actor_id=actor_id, actor_role=actor_role, action=action, case_id=case_id,
        outcome=outcome, details=details or {},
    )
    db.add(entry)
    return entry
