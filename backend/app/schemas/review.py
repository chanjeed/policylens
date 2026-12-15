from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class CaseAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assigned_to: str | None = Field(max_length=64)
    expected_assigned_to: str | None = Field(max_length=64)


class AnalysisRetry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_version: int = Field(strict=True, ge=1)


class ReviewerNoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class DecisionRequest(BaseModel):
    outcome: Literal["approved", "denied", "partial"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] | None = None
    document_version: int = Field(ge=1)
