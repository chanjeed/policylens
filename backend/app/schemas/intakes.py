from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.common import Reference, ShortCode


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


class DuplicateDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: Reference
    decision: Literal["merge", "separate"]


class IntakeCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: ShortCode | None = None
    member_id: Reference | None = None
    provider_npi: Reference | None = None
    service_code: ShortCode | None = None
    service_date: ShortCode | None = None
    diagnosis_codes: list[ShortCode] | None = Field(default=None, max_length=30)
    urgency: Literal["standard", "expedited"] | None = None
