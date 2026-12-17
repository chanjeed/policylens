"""Read-only copilot projections over the current authorized case."""

from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services.auth import Principal
from app.presenters import active_analysis, case_summary, field_projection, redact, utc
from app.database.models import Case, Document, Submission
from app.services.patient_context import patient_context
from app.services.policies.library import published_policies
from app.services.policies.search import policy_candidates


ReadTool = Literal["eligibility", "policy", "history", "code", "case_info"]


def patient_answer(db: Session, item: Case, principal: Principal, calls: set[str]) -> str:
    """Resolve only the current case's member, without accepting model-supplied identifiers."""
    mri = "patient_mri_history" in calls
    denied = "patient_denials" in calls or "patient_denial_reason" in calls
    latest = "patient_latest_decision" in calls or "patient_denial_reason" in calls
    context = patient_context(
        db, item, principal, service="MRI" if mri else None, denied_only=denied, limit=1 if latest else 5,
    )
    if context is None:
        return "Patient information is unavailable for this case."

    lines = []
    if "patient_age" in calls:
        age = context["age"]
        unit = "year" if age == 1 else "years"
        lines.append(f"The patient was {age} {unit} old when this case was received." if age is not None
                     else "Age at case receipt is unavailable.")
    if calls - {"patient_age"}:
        total = context["total"]
        category = ("MRI " if mri else "") + ("denial" if denied else "authorization decision")
        if total != 1:
            category += "s"
        rows = context["decisions"]
        if not rows:
            lines.append(f"No prior {category} were found in the available records.")
        else:
            summary = f"The available records show {total} prior {category}."
            if len(rows) < total:
                summary += " Showing the most recent one." if latest else f" Showing the latest {len(rows)}."
            lines.append(summary)
            for row in rows:
                lines.append(f"- {row['decision_date'][:10]} · {row['service_name']} · {row['decision']}")
                if latest:
                    lines.append(f"  {row['reason'] or 'No reason was recorded.'}")
    return "\n".join(lines)


def policy_summary(result: dict) -> dict | None:
    policy = result.get("policy")
    if not policy:
        return None
    return {key: policy[key] for key in ("id", "version", "plan_id", "title") if key in policy}


def _lookup_code(db: Session, item: Case) -> dict:
    if not item.service_code:
        return {"status": "unknown", "reason": "A service code has not been confirmed."}
    code = redact(item, item.service_code)
    candidates = policy_candidates(
        policies=published_policies(db), plan_id=item.plan_id or "DEMO-HEALTH",
        service_code=item.service_code, received_at=utc(item.received_at).isoformat(),
    )
    return {
        "status": "matched" if candidates else "unknown",
        "code": code,
        "services": sorted({policy.title for policy in candidates}),
        "source": "published_policy_catalog",
    }


def _case_info(db: Session, item: Case, principal: Principal) -> dict:
    analysis = active_analysis(db, item)
    result = analysis.result if analysis else {}
    summary = case_summary(item, result=result)
    fields = field_projection(item, result, principal)
    policy = policy_summary(result) or {}
    channels = db.scalars(select(Submission.channel).where(
        Submission.case_id == item.id,
    ).distinct().order_by(Submission.channel)).all()
    count = db.scalar(select(func.count(Document.id)).where(Document.case_id == item.id))
    service = fields.get("requested_service", {}).get("value")
    if not service and item.plan_id and item.service_code:
        names = _lookup_code(db, item).get("services", [])
        if len(names) == 1:
            service = names[0]
    return {
        **{key: summary[key] for key in ("case_id", "case_number", "status", "urgency", "received_at", "due_at",
                                         "service_code", "document_version")},
        **{key: fields.get(key, {}).get("value") for key in ("member_id", "provider_id", "diagnosis_codes")},
        "plan_id": redact(item, item.plan_id) if item.plan_id else None,
        "requested_service": service,
        "policy_id": policy.get("id"), "policy_version": policy.get("version"),
        "policy_title": policy.get("title"),
        "channels": channels, "document_count": count,
    }


def run_read_tool(db: Session, item: Case, tool: ReadTool, principal: Principal) -> dict:
    if tool == "case_info":
        return _case_info(db, item, principal)
    if tool == "eligibility":
        return {
            "status": "simulated",
            "reason": "Eligibility has not been verified with a payer. The result is a synthetic placeholder.",
        }
    if tool == "policy":
        record = active_analysis(db, item)
        return {"policy": policy_summary(record.result) if record else None}
    if tool == "history":
        submissions = db.scalars(select(Submission).where(Submission.case_id == item.id).order_by(
            Submission.received_at.desc(),
        ).limit(25))
        return {"status": item.status, "submissions": [
            {"channel": submission.channel, "received_at": utc(submission.received_at).isoformat()}
            for submission in submissions
        ]}
    return _lookup_code(db, item)


def tool_answer(tool: ReadTool, result: dict) -> str:
    if tool == "case_info":
        codes = result["diagnosis_codes"]
        diagnoses = ", ".join(map(str, codes)) if isinstance(codes, list) else codes
        policy = result["policy_id"]
        if policy and result["policy_version"]:
            policy += f" v{result['policy_version']}"
        if policy and result["policy_title"]:
            policy += f" ({result['policy_title']})"
        return "\n".join([
            f"Case {result['case_number']} · {result['urgency']} · {result['status'].replace('_', ' ')}",
            f"Requested service: {result['requested_service'] or 'Not confirmed'}",
            f"Service code: {result['service_code'] or 'Not recorded'} · Plan: {result['plan_id'] or 'Not recorded'}",
            f"Diagnosis codes: {diagnoses or 'Not recorded'}",
            f"Received: {result['received_at']:%Y-%m-%d %H:%M UTC}",
            f"Decision deadline: {result['due_at']:%Y-%m-%d %H:%M UTC}",
            f"Submitted via: {', '.join(result['channels']) or 'Not recorded'} · PDFs: {result['document_count']}",
            f"Applicable policy: {policy or 'Not confirmed for the current documents'}",
            f"Member ID: {result['member_id'] or 'Not recorded'} · Provider ID: {result['provider_id'] or 'Not recorded'}",
        ])
    if tool == "eligibility":
        return result["reason"]
    if tool == "history":
        rows = [f"- {row['channel']}: {row['received_at']}" for row in result["submissions"]]
        return f"Case status: {result['status']}. Submission history:\n" + "\n".join(rows)
    service_names = ", ".join(result.get("services", []))
    return (f"{result['code']}: {service_names}" if service_names
            else result.get("reason", "No published service matched the current code."))
