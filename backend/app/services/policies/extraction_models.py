"""Model contracts for policy drafts and source sentence classification."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import lcd_candidates

Code = Annotated[str, StringConstraints(max_length=64, pattern=r"^[a-zA-Z0-9_.-]*$")]
Document = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class SupportingPassage(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    page: int = Field(strict=True, ge=1)
    quote: str = Field(min_length=1, max_length=1000)


class ProposedCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    page: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=1000)
    required_documents: list[Document] = Field(max_length=12)
    any_of: list[str] = Field(default_factory=list, max_length=5)
    supporting_pages: list[SupportingPassage] = Field(default_factory=list, max_length=12)


class PolicyMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    policy_id: Code = ""
    title: str = Field(default="", max_length=200)
    version: Code = ""
    plan_id: Code = ""
    service_type: lcd_candidates.ServiceType = ""
    service_codes: list[Code] = Field(default_factory=list, max_length=32)
    scope: str = Field(default="", max_length=2000)
    limitations: str = Field(default="", max_length=2000)


class Suggestions(PolicyMetadata):
    criteria: list[ProposedCriterion] = Field(min_length=1, max_length=12)


EvidenceLabel = Literal["request", "clinical", "document", "context"]


class EvidenceSelection(PolicyMetadata):
    labels: list[EvidenceLabel]
