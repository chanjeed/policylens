"""Role-scoped information request history."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.auth import Principal
from app.database.models import Case, InformationRequest
from .common import FINAL_STATUSES, utc


def exchanges(db: Session, case: Case, principal: Principal) -> tuple[list[dict[str, Any]], bool]:
    query = select(InformationRequest).where(InformationRequest.case_id == case.id)
    if principal.role == "provider":
        query = query.where(InformationRequest.sent_at.is_not(None))
    exchanges = []
    clinical_draft_pending = False
    for row in db.scalars(query.order_by(InformationRequest.document_version.desc())):
        if not row.sent_at and (row.document_version != case.document_version
                                or case.status in FINAL_STATUSES | {"awaiting_second_review"}):
            continue
        if principal.role == "intake" and not row.sent_at and row.clinical:
            clinical_draft_pending = True
            continue
        item = {
            "id": row.id, "revision": row.revision, "document_version": row.document_version,
            "message": "" if principal.role == "intake" and row.sent_at else row.message,
            "requires_pdf": row.requires_pdf, "due_at": utc(row.due_at),
            "sent_at": utc(row.sent_at) if row.sent_at else None,
            "answered_at": utc(row.answered_at) if row.answered_at else None,
            "pdf_received": row.document_id is not None,
        }
        if principal.role != "intake":
            item["response"] = row.response
        if principal.permits("review_documents"):
            item.update(sent_by=row.sent_by, document_id=row.document_id)
        exchanges.append(item)
    return exchanges, clinical_draft_pending
