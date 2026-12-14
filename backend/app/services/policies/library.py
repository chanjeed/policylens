"""Validation and publication of policy editions reviewed by a system administrator."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import PolicyVersion
from app.services.policies.search import Criterion, Policy
from app.core.errors import WorkflowError


Source = Literal["synthetic", "cms", "public"]
Code = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
DocumentName = Annotated[str, StringConstraints(min_length=1, max_length=200)]
RuleText = Annotated[str, StringConstraints(min_length=1, max_length=1000)]
Page = Annotated[int, Field(strict=True, ge=1, le=200)]


class Rule(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    id: Code
    text: RuleText
    page: Page
    required_documents: list[DocumentName] = Field(default_factory=list, max_length=12)
    supporting_pages: list[Page] = Field(default_factory=list, max_length=12)
    any_of: list[RuleText] = Field(default_factory=list, max_length=5)


class Definition(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    source: Source
    policy_id: Code
    title: str = Field(min_length=1, max_length=200)
    version: Code
    plan_id: Code
    service_type: str = Field(default="", max_length=64)
    service_codes: list[Code] = Field(min_length=1, max_length=32)
    effective_date: date
    scope: str = Field(default="", max_length=2000)
    limitations: str = Field(default="", max_length=2000)
    criteria: list[Rule] = Field(min_length=1, max_length=12)

    @property
    def identity(self) -> str:
        return f"{self.plan_id}:{self.policy_id}".upper()

    @property
    def version_key(self) -> str:
        return f"{self.identity}:{self.version}".upper()

    @property
    def effective_key(self) -> str:
        return f"{self.identity}:{self.effective_date}"

    def checked(self, pages: list[str]) -> dict:
        if sum(max(1, len(rule.any_of)) for rule in self.criteria) > 24:
            raise WorkflowError(422, "too_many_paths")
        # Each branch gets a distinct ID when expanded for the model.
        ids = set()
        for rule in self.criteria:
            keys = [rule.id, *(f"{rule.id}-{i + 1}" for i in range(len(rule.any_of)))]
            if ids.intersection(keys):
                raise WorkflowError(422, "invalid_policy")
            ids.update(keys)
            for page in [rule.page, *rule.supporting_pages]:
                if page > len(pages) or not pages[page - 1].strip():
                    raise WorkflowError(422, "invalid_policy")
        return self.model_dump(mode="json")


def blank_definition(source: Source) -> dict:
    return {
        "source": source, "policy_id": "", "title": "", "version": "", "plan_id": "",
        "service_type": "", "service_codes": [], "effective_date": "", "scope": "",
        "limitations": "", "criteria": [],
    }


def publish(db: Session, row: PolicyVersion) -> None:
    definition = Definition.model_validate(row.definition)
    row.definition = definition.checked(row.pages)
    others = select(PolicyVersion.id).where(PolicyVersion.id != row.id)
    if db.scalar(others.where(PolicyVersion.version_key == definition.version_key)):
        raise WorkflowError(409, "duplicate_version")
    if db.scalar(others.where(PolicyVersion.effective_key == definition.effective_key)):
        raise WorkflowError(409, "duplicate_effective_date")
    row.version_key = definition.version_key
    row.effective_key = definition.effective_key
    row.status = "published"
    row.error_code = None


def applied_edition(db: Session, result: dict) -> PolicyVersion | None:
    """Resolve only the immutable library edition captured by the case worker."""
    policy = result.get("policy") or {}
    path = policy.get("path")
    if not isinstance(path, str) or not path.startswith("library/"):
        return None
    row = db.get(PolicyVersion, path.removeprefix("library/"))
    if not row or row.status not in {"published", "retired"}:
        return None
    definition = row.definition
    if (policy.get("id"), policy.get("version"), policy.get("plan_id")) != (
        definition["policy_id"], definition["version"], definition["plan_id"],
    ):
        return None
    return row


def published_policies(db: Session) -> tuple[Policy, ...]:
    """Load the catalog without transferring PDFs or page bodies."""
    records = db.execute(
        select(PolicyVersion.id, PolicyVersion.definition).where(PolicyVersion.status == "published")
    )
    return tuple(
        Policy(
            id=d["policy_id"], version=d["version"], title=d["title"], plan_id=d["plan_id"],
            service_type=d["service_type"], service_codes=tuple(code.upper() for code in d["service_codes"]),
            effective_date=date.fromisoformat(d["effective_date"]), path=f"library/{record_id}",
            scope=d["scope"], limitations=d["limitations"], source=d["source"], record_id=record_id,
            criteria=tuple(
                Criterion(r["id"], r["text"], tuple(r["required_documents"]), r["page"],
                          tuple(r["supporting_pages"]), tuple(r["any_of"]))
                for r in d["criteria"]
            ),
        )
        for record_id, d in records
    )
