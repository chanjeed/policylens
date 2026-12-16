"""Authenticated workbench questions outside individual cases."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app.agents.copilot import queue, workspace
from app.agents.copilot.progress import report
from app.agents.copilot.streaming import stream
from app.core.errors import WorkflowError
from app.database.models import PolicyVersion
from app.dependencies.access import Authenticated, Database, deny, record
from app.libs.ai.model_client import AnalysisUnavailable
from app.services.auth import COOKIE_NAME, authenticate


router = APIRouter(tags=["Copilot"])
ACTION = "workspace_copilot"


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    scope: Literal["queue", "library", "policy", "operations"]
    question: str = Field(min_length=1, max_length=1000)
    policy_id: str | None = Field(default=None, min_length=1, max_length=36)
    previous: str | None = Field(default=None, max_length=2048)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    next_page: bool = Field(default=False, strict=True)


@router.post("/api/copilot/stream", response_model=None)
@router.post("/api/copilot", response_model=None)
def ask(body: Question, request: Request, db: Database, principal: Authenticated):
    allowed = {
        "queue": principal.role != "systemadmin",
        "operations": principal.role == "systemadmin",
        "policy": principal.permits("manage_policies"),
        "library": principal.permits("manage_policies"),
    }
    if not allowed[body.scope]:
        deny(db, principal, ACTION, "permission_required")
    if (body.scope == "policy") != bool(body.policy_id) or (body.next_page and body.scope != "queue"):
        deny(db, principal, ACTION, "invalid_scope", status=422)
    revision = None
    if body.policy_id:
        policy = db.get(PolicyVersion, body.policy_id)
        if not policy:
            deny(db, principal, ACTION, "policy_not_found", status=404)
        revision = policy.revision
    db.commit()
    def work():
        return _answer(body, request, db, principal, revision)
    if request.url.path.endswith("/stream"):
        return stream(work, lambda: _cancel(db, principal))
    return work()


def _cancel(db, principal):
    db.rollback()
    record(db, principal, ACTION, "cancelled")


def _answer(body, request, db, principal, revision):
    metrics = {"scope": body.scope}
    extra = {}
    try:
        if body.scope == "queue":
            answer, links, context, more = queue.run(db, principal, body, request.cookies[COOKIE_NAME], metrics)
            mode = metrics.pop("result_mode", "agent")
            extra["more"] = more
        else:
            answer, links, context = workspace.run(db, principal, body, metrics)
            mode = "agent"
    except WorkflowError as error:
        deny(db, principal, ACTION, error.code, status=error.status_code)
    except AnalysisUnavailable:
        # A model failure cannot authorize a less restrictive query.
        answer, links, context, mode = "Copilot is unavailable. Please try again.", [], body.previous or "", "fallback"
    report("validating")
    db.rollback()
    if authenticate(db, request.cookies.get(COOKIE_NAME)) != principal:
        deny(db, principal, ACTION, "session_required", status=401)
    if body.policy_id:
        current = db.get(PolicyVersion, body.policy_id, populate_existing=True)
        if not current or current.revision != revision:
            deny(db, principal, ACTION, "policy_changed", status=409)
    record(db, principal, ACTION, "allowed", details={"mode": mode, **metrics})
    return {"mode": mode, "answer": answer, "links": links, "context": context, **extra,
            **({"fallback_reason": metrics["fallback_reason"]} if "fallback_reason" in metrics else {}),
            **({"provider": metrics["provider"]} if mode == "agent" else {})}
