"""Read-only copilot projections over the current authorized case."""

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .api_presenters import active_analysis, redact, utc
from .models import Case, Submission
from .policy_search import load_policies


ReadTool = Literal["eligibility", "policy", "history", "code"]


def policy_summary(result: dict) -> dict | None:
    policy = result.get("policy")
    if not policy:
        return None
    return {key: policy[key] for key in ("id", "version", "plan_id", "title") if key in policy}


def _lookup_code(item: Case) -> dict:
    if not item.service_code:
        return {"status": "unknown", "reason": "A service code has not been confirmed."}
    code = redact(item, item.service_code)
    try:
        candidates = [policy for policy in load_policies() if item.service_code.upper() in policy.service_codes]
    except (OSError, ValueError, KeyError):
        return {"status": "unavailable", "reason": "The synthetic code catalog is unavailable."}
    return {
        "status": "matched" if candidates else "unknown",
        "code": code,
        "services": sorted({policy.title for policy in candidates}),
        "source": "synthetic_policy_catalog",
    }


def run_read_tool(db: Session, item: Case, tool: ReadTool) -> dict:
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
    return _lookup_code(item)


def tool_answer(tool: ReadTool, result: dict) -> str:
    if tool == "eligibility":
        return result["reason"]
    if tool == "history":
        rows = [f"- {row['channel']}: {row['received_at']}" for row in result["submissions"]]
        return f"Case status: {result['status']}. Submission history:\n" + "\n".join(rows)
    service_names = ", ".join(result.get("services", []))
    return (f"{result['code']}: {service_names}" if service_names
            else result.get("reason", "No service matched the current code in the synthetic catalog."))
