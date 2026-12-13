"""Advisory pre-submission checklist, independent of clinical analysis."""

from datetime import UTC, datetime
from importlib.util import find_spec
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .api_schemas import ShortCode
from .policy_search import Policy, load_policies, policy_candidates


class ServiceLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: ShortCode
    service_code: ShortCode


class Checklist(BaseModel):
    status: Literal["matched", "unmatched", "ambiguous", "incomplete"]
    policy_id: str | None = None
    version: str | None = None
    title: str | None = None
    documents: list[str] = Field(default_factory=list)


def catalog(db: Session) -> tuple[Policy, ...]:
    # The standalone demo ships only the fixed catalog. Never fall back from
    # an empty, retired or temporarily unavailable managed library.
    if find_spec(f"{__package__}.policy_library") is None:
        return load_policies()
    from .policy_library import published_policies

    return published_policies(db)


def preview(db: Session, service: ServiceLookup) -> Checklist:
    matches = policy_candidates(
        plan_id=service.plan_id, service_code=service.service_code,
        received_at=datetime.now(UTC).isoformat(), policies=catalog(db),
    )
    if len(matches) != 1:
        return Checklist(status="ambiguous" if matches else "unmatched")

    policy = matches[0]
    names = {}
    complete = bool(policy.criteria)
    for rule in policy.criteria:
        if not any(name.strip() for name in rule.required_documents):
            complete = False
        for raw in rule.required_documents:
            name = " ".join(raw.split())
            if name:
                names.setdefault(name.casefold(), name)
    return Checklist(
        status="matched" if complete else "incomplete",
        policy_id=policy.id, version=policy.version, title=policy.title, documents=list(names.values()),
    )
