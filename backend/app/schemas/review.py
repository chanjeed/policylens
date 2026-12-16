from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


FeedbackCode = Literal[
    "missing_evidence", "policy_interpretation", "criterion_assessment",
    "additional_documentation", "clinical_judgment", "other",
]


class CaseWithdrawal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    requester_confirmed: bool = Field(default=False, strict=True)


class CaseAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assigned_to: str | None = Field(max_length=64)
    expected_assigned_to: str | None = Field(max_length=64)


class AnalysisRetry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_version: int = Field(strict=True, ge=1)


class PolicyReanalysis(AnalysisRetry):
    policy_record_id: str = Field(min_length=1, max_length=36)


class ReviewerNoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class DecisionRequest(BaseModel):
    outcome: Literal["approved", "denied", "partial"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] | None = None
    document_version: int = Field(ge=1)
    feedback_code: FeedbackCode | None = None


class FeedbackReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_version: int = Field(strict=True, ge=1)
    status: Literal["selected", "dismissed", "accepted"]
    synthetic_id: str | None = Field(default=None, min_length=1, max_length=64)
    fixture_digest: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def check_fixture(self):
        required = self.status == "accepted"
        if (self.synthetic_id is not None) != required or (self.fixture_digest is not None) != required:
            raise ValueError("Only acceptance requires a reviewed fixture ID and digest.")
        return self
