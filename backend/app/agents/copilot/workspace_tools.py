"""Read-only workspace facts. Link IDs are for the UI, separate from model text."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import WorkflowError
from app.database.models import PolicyVersion
from app.services.auth import Principal
from app.services.operations import snapshot


LIMIT = 5


def _library(db: Session, plan) -> list[dict]:
    query = select(PolicyVersion).order_by(PolicyVersion.created_at.desc(), PolicyVersion.id)
    if plan.status:
        query = query.where(PolicyVersion.status == plan.status)
    terms = [term.strip().casefold() for term in plan.terms]
    hits = []
    count = 0
    for row in db.scalars(query.execution_options(yield_per=50)):
        definition = row.definition
        values = [definition.get(field) or "" for field in ("title", "policy_id", "plan_id", "service_type")]
        index = " ".join([row.filename, *values, *definition.get("service_codes", [])]).casefold()
        if all(term in index for term in terms):
            count += 1
            if count <= LIMIT:
                title = definition.get("title") or row.filename
                hits.append({"id": row.id, "text": f"{title} · {row.status}"})
    if not count:
        return [{"text": "No matches. Try a title keyword, plan ID or service code."}]
    heading = f"{count} {'match' if count == 1 else 'matches'}."
    if count > LIMIT:
        heading += f" Showing the first {LIMIT}."
    return [{"text": heading}, *hits]


def _policy(db: Session, policy_id: str, plan) -> list[dict]:
    row = db.get(PolicyVersion, policy_id)
    if row is None:
        raise WorkflowError(404, "policy_not_found")
    data = row.definition
    prefix = f"{row.status.title()} · {data.get('policy_id', '')} {data.get('version', '')}".strip()
    if plan.tool == "limitations":
        return [{"text": prefix + "\n" + (data.get("limitations") or "No limitations recorded.")}]
    if plan.tool == "coverage":
        codes = ", ".join(data.get("service_codes", [])) or "—"
        return [{"text": f"{prefix}\nPlan: {data.get('plan_id') or '—'} · Effective: {data.get('effective_date') or '—'}"
                         f"\nService codes: {codes}\n{data.get('scope') or ''}"}]
    criteria = data.get("criteria", [])
    terms = [term.strip().casefold() for term in plan.terms if term.strip()]
    if terms:
        matches = []
        for item in criteria:
            fields = [item.get("id", ""), item["text"], *item.get("required_documents", [])]
            index = " ".join(fields).casefold()
            if all(term in index for term in terms):
                matches.append(item)
        criteria = matches
    if not criteria:
        message = "No matching criteria." if terms else "No criteria recorded."
        return [{"text": f"{prefix}\n{message}"}]
    heading = f"{len(criteria)} {'criterion' if len(criteria) == 1 else 'criteria'}."
    if len(criteria) > LIMIT:
        heading += f" Showing the first {LIMIT}. See the policy for the remaining criteria."
    facts = [{"text": f"{prefix}\n{heading}"}]
    for item in criteria[:LIMIT]:
        text = f"p. {item['page']} · {item['text']}"
        if item.get("required_documents"):
            text += "\nDocuments: " + ", ".join(item["required_documents"])
        facts.append({"text": text})
    return facts


def _operations(db: Session, tool: str) -> list[dict]:
    data = snapshot(db)
    if tool == "trend":
        text = (f"{sum(data.trend)} analyses completed in 24 hours. The latest 12 hours accounted for "
                f"{sum(data.trend[-12:])}, compared with {sum(data.trend[:12])} in the preceding 12 hours.")
    else:
        text = (f"Overdue: {data.overdue} · Due within 24 hours: {data.due_24h} · Needs review: {data.needs_review}"
                f"\nAnalysis jobs: {data.jobs.queued} queued, {data.jobs.running} running, "
                f"{data.jobs.failed} failed across all time.")
    return [{"text": f"As of {data.generated_at.isoformat()}\n{text}"}]


def read(db: Session, principal: Principal, scope: str, policy_id: str | None, plan) -> list[dict]:
    if scope == "operations" and plan.tool in ("backlog", "trend"):
        if principal.role != "systemadmin":
            raise WorkflowError(403, "permission_required")
        return _operations(db, plan.tool)
    if scope in ("library", "policy") and not principal.permits("manage_policies"):
        raise WorkflowError(403, "permission_required")
    if scope == "library" and plan.tool == "search":
        return _library(db, plan)
    if scope == "policy" and policy_id and plan.tool in ("coverage", "limitations", "criteria"):
        return _policy(db, policy_id, plan)
    raise WorkflowError(422, "unsupported_tool")
