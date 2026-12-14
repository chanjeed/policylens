"""Validated request contracts for the synthetic review API."""

from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator


Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
ShortCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class DuplicateDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: Reference
    decision: Literal["merge", "separate"]


class AnalysisRetry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_version: int = Field(strict=True, ge=1)


class SessionRequest(BaseModel):
    account: Reference


class PortalDocument(BaseModel):
    filename: Annotated[str, StringConstraints(min_length=1, max_length=180)]
    content_base64: Annotated[str, StringConstraints(min_length=1, max_length=60_000_000)]


class PortalRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def reject_fhir(cls, data):
        if isinstance(data, dict) and "resourceType" in data:
            raise ValueError("FHIR resources require Claim/$submit")
        return data

    external_id: Reference | None = None
    case_id: Reference | None = None
    submission_id: Reference | None = None
    member_id: Reference | None = None
    provider_id: Reference | None = None
    provider_npi: Reference | None = None
    encounter_id: Reference | None = None
    requested_units: int | None = Field(default=None, strict=True, ge=1, le=2**31 - 1)
    service_code: ShortCode | None = None
    service_date: ShortCode | None = None
    diagnosis_codes: list[ShortCode] = Field(default_factory=list, max_length=30)
    urgency: Literal["standard", "expedited"] = "standard"
    estimated_cost: int | None = Field(default=None, ge=0, le=10_000_000)
    policy_id: ShortCode | None = None
    plan_id: ShortCode | None = None
    documents: list[PortalDocument] = Field(default_factory=list, max_length=4)

    def payload(self) -> dict[str, Any]:
        data = self.model_dump(exclude_none=True)
        if self.external_id is None and self.case_id is not None:
            data["external_id"] = self.case_id
        return data


class ComposeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    document_version: int = Field(ge=1)
    revision: int = Field(ge=0)
    suggestion_ids: list[Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]] = Field(
        min_length=1, max_length=24,
    )


class InformationRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["save", "send"]
    confirmed: StrictBool = False
    document_version: int = Field(ge=1)
    revision: int = Field(ge=0)
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    due_at: AwareDatetime
    requires_pdf: bool = True


class DecisionRequest(BaseModel):
    outcome: Literal["approved", "denied", "partial"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] | None = None
    document_version: int = Field(ge=1)


class IntakeCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    member_id: Reference | None = None
    provider_npi: Reference | None = None
    service_code: ShortCode | None = None
    service_date: ShortCode | None = None
    diagnosis_codes: list[ShortCode] | None = Field(default=None, max_length=30)
    urgency: Literal["standard", "expedited"] | None = None


class CopilotRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
