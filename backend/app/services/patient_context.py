"""Read the synthetic history of an already authorized case, as of receipt."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import utc
from app.database.models import Case, HistoricalDecision, Patient, now
from app.services.auth import Principal


def patient_context(db: Session, case: Case, principal: Principal, *,
                    service=None, denied_only=False, limit=5):
    if (principal.role not in {"nurse", "physician"} or not principal.permits("review_documents")
            or not case.member_id or case.merged_into):
        return None
    profile = db.execute(select(Patient.birth_date, Patient.gender).where(
        Patient.id == case.member_id,
    )).one_or_none()
    if profile is None:
        return None
    received = utc(case.received_at)
    birth, day = profile.birth_date, received.date()
    age = day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))
    history = HistoricalDecision
    conditions = [history.patient_id == case.member_id, history.decision_date < min(received, now())]
    if service == "MRI":
        conditions.append(history.service_name.ilike("% MRI"))
    elif service is not None:
        conditions.append(history.service_name == service)
    if denied_only:
        conditions.append(history.decision == "denied")
    rows = db.execute(select(
        history.decision_date, history.service_name, history.decision, history.reason,
        func.count().over().label("total"),
    ).where(*conditions).order_by(history.decision_date.desc(), history.id.desc()).limit(
        max(1, min(20, limit)),
    )).all()
    return {
        "age": age if age >= 0 else None,
        "gender": profile.gender,
        "total": rows[0].total if rows else 0,
        "decisions": [{
            "decision_date": utc(row.decision_date).isoformat(), "service_name": row.service_name,
            "decision": row.decision, "reason": row.reason,
        } for row in rows],
    }
