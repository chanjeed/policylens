"""Case queue, case details, and analysis retries."""

from fastapi import APIRouter
from sqlalchemy import case as sql_case, select

from app.core.errors import WorkflowError
from app.services.cases import analysis_jobs
from app.dependencies.access import Authenticated, Database, deny, record
from ..presenters import FINAL_STATUSES, case_detail, case_summary, utc
from app.schemas import AnalysisRetry
from app.database.models import Case, InformationRequest
from .shared import require_capability, require_case


router = APIRouter(prefix="/api/cases")


@router.get("")
def cases(db: Database, principal: Authenticated, inbox: bool = False) -> dict:
    if principal.role == "systemadmin":
        deny(db, principal, "queue_view", "permission_required")
    current_request = ((Case.id == InformationRequest.case_id)
                       & (Case.document_version == InformationRequest.document_version))
    if principal.role == "intake":
        current_request &= InformationRequest.sent_at.is_not(None) | InformationRequest.clinical.is_(False)
    query = select(Case, InformationRequest.due_at, InformationRequest.sent_at).outerjoin(
        InformationRequest, current_request,
    ).where(Case.merged_into.is_(None))
    if principal.provider_id:
        query = query.where(Case.provider_id == principal.provider_id)
    if inbox:
        query = query.where(Case.status == "pended_info" if principal.provider_id else (
            InformationRequest.sent_at.is_(None) & InformationRequest.id.is_not(None)
            & Case.status.not_in(FINAL_STATUSES | {"awaiting_second_review"})
        )).order_by(InformationRequest.due_at, Case.id)
    else:
        query = query.order_by(
            sql_case((Case.status.in_(FINAL_STATUSES), 1), else_=0), Case.deadline_at, Case.received_at, Case.id,
        ).limit(100)
    results = []
    for item, due_at, sent_at in db.execute(query):
        summary = case_summary(item)
        if sent_at and item.status == "pended_info":
            summary["response_due_at"] = utc(due_at)
            if principal.provider_id:
                summary["reason"] = "Respond to the information request."
        elif (due_at and not principal.provider_id
              and item.status not in FINAL_STATUSES | {"awaiting_second_review"}):
            summary["reason"] = "Review the information request draft."
        results.append(summary)
    record(db, principal, "queue_view", "allowed", details={"case_count": len(results)})
    return {"cases": results}


@router.get("/{case_id}")
def case_view(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "case_view")
    result = case_detail(db, item, principal)
    record(db, principal, "case_view", "allowed", case_id=item.id)
    return result


@router.post("/{case_id}/analysis/retry", status_code=202)
def retry_analysis(case_id: str, body: AnalysisRetry, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "analysis_retry")
    require_capability(db, principal, "retry_analysis", "analysis_retry", item.id)
    try:
        analysis_jobs.retry_analysis(db, case_id=item.id, document_version=body.document_version,
                                actor_id=principal.account, actor_role=principal.role)
    except WorkflowError as error:
        deny(db, principal, "analysis_retry", error.code, status=error.status_code, case_id=item.id)
    db.commit()
    return {"analysis_status": "queued", "document_version": body.document_version}
