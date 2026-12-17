"""Validation and publication of policy editions reviewed by a system administrator."""

from datetime import date
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select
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
    criteria: list[Rule] = Field(min_length=1)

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


def new_version_definition(db: Session, base: PolicyVersion) -> dict:
    """Suggest the next suffix in the same series, including in-progress drafts."""
    original = base.definition
    fields = PolicyVersion.definition
    versions = db.scalars(select(fields["version"].as_string()).where(
        func.upper(fields["plan_id"].as_string()) == original["plan_id"].upper(),
        func.upper(fields["policy_id"].as_string()) == original["policy_id"].upper(),
    ))
    used = {value.upper() for value in versions if value}
    version = original["version"]
    suffix = re.search(r"[0-9]+$", version)
    prefix = version[:suffix.start()] if suffix else version + "."
    width = len(suffix.group()) if suffix and suffix.group().startswith("0") else 1
    numbers = [int(tail) for value in used if value.startswith(prefix.upper())
               and (tail := value[len(prefix):]).isascii() and tail.isdigit()]
    proposed = prefix + str(max(numbers, default=0) + 1).zfill(width)
    if len(proposed) > 64:
        proposed = next(str(n) for n in range(1, len(used) + 2) if str(n) not in used)
    return {**blank_definition(original["source"]), "base_edition_id": base.id,
            "plan_id": original["plan_id"], "policy_id": original["policy_id"], "version": proposed}


def publish(db: Session, row: PolicyVersion) -> None:
    definition = Definition.model_validate({k: v for k, v in row.definition.items() if k != "base_edition_id"})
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
