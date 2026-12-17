"""Optional work distribution, independent of clinical authorization."""

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.constants import FINAL_STATUSES
from app.core.errors import WorkflowError
from app.database.models import Case
from app.services.auth import Principal, active_users


def assignees(db: Session, actor: Principal) -> list[dict[str, str]]:
    return [
        {"account": reviewer.account, "role": reviewer.role}
        for reviewer in active_users(db)
        if reviewer.role in {"nurse", "physician"}
        and (actor.role == "intake" or actor.account == reviewer.account
             or (actor.role == "nurse" and reviewer.role == "physician"))
    ]


def assign(db: Session, actor: Principal, case_id: str, target: str | None, expected: str | None) -> None:
    if target is None:
        if actor.role != "intake" and expected != actor.account:
            raise WorkflowError(403, "assignment_release_forbidden")
    elif target not in {entry["account"] for entry in assignees(db, actor)}:
        raise WorkflowError(403, "assignee_not_allowed")

    # Compare and change in one statement so concurrent claims cannot silently overwrite one another.
    changed = db.execute(update(Case).where(
        Case.id == case_id, Case.merged_into.is_(None), Case.assigned_to == expected,
        Case.status.not_in(FINAL_STATUSES),
    ).values(assigned_to=target))
    if changed.rowcount != 1:
        raise WorkflowError(409, "assignment_conflict")
