"""Review synthetic regression examples independently of a physician's signed decision."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import WorkflowError
from app.database.models import Case, Decision, FeedbackCandidate
from app.schemas.review import FeedbackReview
from app.services import feedback_fixtures
from app.services.cases.common import locked_case


TRANSITIONS = {"pending": {"selected", "dismissed"}, "selected": {"accepted", "dismissed"}}


def _available(db: Session, case: Case) -> list[dict]:
    used = set(db.scalars(select(FeedbackCandidate.synthetic_id).where(
        FeedbackCandidate.synthetic_id.is_not(None),
    )))
    try:
        catalog = feedback_fixtures.fixtures()
    except ValueError as error:
        raise WorkflowError(503, "feedback_catalog_unavailable") from error
    fields = ("case_id", "digest", "plan_id", "service_code", "policy_id",
              "expected_recommendation", "expected_criteria")
    return [
        {key: row[key] for key in fields}
        for row in catalog
        if row["service_code"] == case.service_code and row["plan_id"] == case.plan_id
        and row["case_id"] not in used
    ]


def _candidate(case: Case):
    return select(FeedbackCandidate, Decision.feedback_code).join(Decision).where(
        Decision.case_id == case.id, Decision.document_version == case.document_version,
        Decision.confirmed.is_(True), Decision.feedback_code.is_not(None),
    )


def feedback_view(db: Session, case: Case) -> dict:
    row = db.execute(_candidate(case)).one_or_none()
    if row is None:
        return {"candidate": None, "fixtures": []}
    candidate, code = row
    return {
        "candidate": {
            "decision_id": candidate.decision_id, "status": candidate.status,
            "synthetic_id": candidate.synthetic_id, "feedback_code": code,
        },
        "fixtures": _available(db, case) if candidate.status == "selected" else [],
    }


def review_feedback(db: Session, case_id: str, decision_id: str, body: FeedbackReview) -> tuple[dict, str]:
    case = locked_case(db, case_id)
    if body.document_version != case.document_version:
        raise WorkflowError(409, "stale_document_version")
    candidate = db.scalar(_candidate(case).where(Decision.id == decision_id).with_for_update())
    if candidate is None:
        raise WorkflowError(404, "feedback_not_found")
    if (candidate.status == body.status and candidate.synthetic_id == body.synthetic_id
            and candidate.fixture_digest == body.fixture_digest):
        return feedback_view(db, case), "unchanged"
    if body.status not in TRANSITIONS.get(candidate.status, set()):
        raise WorkflowError(409, "feedback_transition_conflict")
    if body.status == "accepted":
        if not any(row["case_id"] == body.synthetic_id and row["digest"] == body.fixture_digest
                   for row in _available(db, case)):
            raise WorkflowError(409, "feedback_fixture_conflict")
        candidate.synthetic_id = body.synthetic_id
        candidate.fixture_digest = body.fixture_digest
    candidate.status = body.status
    try:
        db.flush()
    except IntegrityError as error:
        # Another case may have claimed the same synthetic example concurrently.
        raise WorkflowError(409, "feedback_fixture_conflict") from error
    return feedback_view(db, case), candidate.status
