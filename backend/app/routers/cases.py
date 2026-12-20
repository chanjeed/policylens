"""Case queue, case details, and analysis retries."""

from typing import Annotated, Literal
from urllib.parse import unquote

from fastapi import APIRouter, Header, Query
from sqlalchemy import case as sql_case, literal, select

from app.core.errors import WorkflowError
from app.services.cases import analysis_jobs, assignments, policy_change, queue
from app.schemas.review import CaseAssignment, PolicyReanalysis
from app.dependencies.access import Authenticated, Database, deny, record
from ..presenters import FINAL_STATUSES, case_detail, case_summary, utc
from app.schemas import AnalysisRetry
from app.database.models import Analysis, Case, Document, InformationRequest, Job
from app.presenters.fields import VISIBLE_GAPS, urgency_review
from .shared import PageSize, require_capability, require_case


router = APIRouter(prefix="/api/cases")


def require_assignment_access(db: Database, principal: Authenticated, action: str) -> None:
    if principal.role not in {"intake", "nurse", "physician"}:
        deny(db, principal, action, "permission_required")


@router.get("/assignees")
def assignees(db: Database, principal: Authenticated) -> dict:
    require_assignment_access(db, principal, "assignees_view")
    return {"assignees": assignments.assignees(db, principal)}


@router.post("/{case_id}/assignment")
def assign_case(case_id: str, body: CaseAssignment, db: Database, principal: Authenticated) -> dict:
    require_assignment_access(db, principal, "case_assignment")
    item = require_case(db, principal, case_id, "case_assignment")
    if item.id != case_id:
        deny(db, principal, "case_assignment", "assignment_conflict", status=409, case_id=item.id)
    try:
        assignments.assign(db, principal, item.id, body.assigned_to, body.expected_assigned_to)
    except WorkflowError as error:
        deny(db, principal, "case_assignment", error.code, status=error.status_code, case_id=item.id)
    record(db, principal, "case_assignment", "allowed", case_id=item.id,
           details={"previous": body.expected_assigned_to, "assigned_to": body.assigned_to})
    return {"assigned_to": body.assigned_to}


@router.get("")
def cases(
    db: Database, principal: Authenticated, inbox: bool = False,
    assignment: Literal["mine", "unassigned"] | None = None,
    page: Annotated[int | None, Query(ge=1)] = None,
    page_size: PageSize | None = None,
    search: Annotated[str, Header(alias="X-Queue-Search", max_length=2048)] = "",
    urgency: Literal["standard", "expedited", "unverified"] | None = None,
    status: Annotated[str | None, Query(max_length=32)] = None,
    actionable: bool = False,
    metric: Literal["open", "expedited", "overdue", "upcoming", "needs_review"] | None = None,
    sort: Literal["case", "service", "urgency", "deadline", "status", "assignment"] | None = None,
    direction: Literal["asc", "desc"] = "asc",
) -> dict:
    if principal.role == "systemadmin":
        deny(db, principal, "queue_view", "permission_required")
    if assignment or sort == "assignment":
        require_assignment_access(db, principal, "queue_view")
    current_request = ((Case.id == InformationRequest.case_id)
                       & (Case.document_version == InformationRequest.document_version))
    if principal.role == "intake":
        current_request &= InformationRequest.sent_at.is_not(None) | InformationRequest.clinical.is_(False)
    query = select(Case, InformationRequest.due_at, InformationRequest.sent_at).outerjoin(
        InformationRequest, current_request,
    ).where(Case.merged_into.is_(None))
    if principal.provider_id:
        query = query.where(Case.provider_id == principal.provider_id)
    if assignment:
        query = query.where(Case.assigned_to == (principal.account if assignment == "mine" else None))
    if inbox:
        query = query.where(Case.status == "pended_info" if principal.provider_id else (
            InformationRequest.sent_at.is_(None) & InformationRequest.id.is_not(None)
            & Case.status.not_in(FINAL_STATUSES | {"awaiting_second_review"})
        )).order_by(InformationRequest.due_at, Case.id)
    else:
        query = query.order_by(
            sql_case((Case.status.in_(FINAL_STATUSES), 1), else_=0), Case.deadline_at, Case.received_at, Case.id,
        )
    reading, has_fax = literal(None), literal(False)
    if principal.role != "provider":
        reading = select(Analysis.result["extracted"]["urgency"]).where(
            Analysis.case_id == Case.id, Analysis.document_version == Case.document_version,
        ).scalar_subquery()
        has_fax = select(Document.id).where(Document.case_id == Case.id, Document.kind == "fax").exists()
    failed = signed = literal(False)
    if principal.permits("review_documents"):
        failed = select(Job.id).where(
            Job.case_id == Case.id, Job.document_version == Case.document_version, Job.status == "failed",
        ).exists() & ~select(Analysis.id).where(
            Analysis.case_id == Case.id, Analysis.document_version == Case.document_version,
        ).exists()
    if principal.permits("decide"):
        signed = queue.already_signed(principal)
    query = query.add_columns(failed, signed, reading, has_fax)
    metadata = {}
    if page or page_size or search or urgency or status or actionable or metric or sort:
        if not inbox and sort is None:
            sort = "case"
        rows, metadata = queue.paginate(
            db, principal, query, page=page or 1, size=page_size or 10,
            search=unquote(search).strip().casefold(), urgency=urgency, status=status,
            actionable=actionable, metric=metric, sort=sort, descending=direction == "desc",
        )
    else:
        # Preserve the original contract for non-paginated API clients.
        rows = db.execute(query if inbox else query.limit(100))
    results = []
    for item, due_at, sent_at, analysis_failed, signed_by_me, field, fax in rows:
        summary = case_summary(item)
        if signed_by_me:
            summary["already_signed"] = True
        if item.status == "needs_review" and principal.permits("review_documents"):
            needs_details = analysis_failed or any(key in VISIBLE_GAPS for key in item.missing_fields) or (
                due_at is not None and sent_at is None
            )
            summary["review_panel"] = "overview" if needs_details else "evidence"
        if principal.role != "provider":
            summary["assigned_to"] = item.assigned_to
        if sent_at and item.status == "pended_info":
            summary["response_due_at"] = utc(due_at)
            if principal.provider_id:
                summary["reason"] = "Respond to the information request."
        elif (due_at and not principal.provider_id
              and item.status not in FINAL_STATUSES | {"awaiting_second_review"}):
            summary["reason"] = "Review the information request draft."
        verification = urgency_review(item, field, fax)
        if verification:
            summary["urgency_review"] = verification
            if principal.role == "intake" and item.status == "needs_review":
                notice = "Verify possible expedited urgency." if verification == "possible_expedited" else "Verify urgency."
                summary["reason"] = f"{notice} {summary['reason']}"
        results.append(summary)
    record(db, principal, "queue_view", "allowed", details={"case_count": len(results)})
    return {"cases": results, **metadata}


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


@router.post("/{case_id}/analysis/reanalyze", status_code=202)
def reanalyze_policy(case_id: str, body: PolicyReanalysis, db: Database, principal: Authenticated) -> dict:
    action = "policy_reanalysis"
    item = require_case(db, principal, case_id, action)
    require_capability(db, principal, "review_documents", action, item.id)
    require_capability(db, principal, "retry_analysis", action, item.id)
    if item.id != case_id:
        deny(db, principal, action, "case_merged", status=409, case_id=item.id)
    try:
        version = policy_change.reanalyze(
            db, case_id=item.id, document_version=body.document_version, policy_record_id=body.policy_record_id,
            actor_id=principal.account, actor_role=principal.role,
        )
    except WorkflowError as error:
        deny(db, principal, action, error.code, status=error.status_code, case_id=item.id)
    db.commit()
    return {"analysis_status": "queued", "document_version": version}
