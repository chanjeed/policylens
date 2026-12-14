from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class AnalysisRetry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_version: int = Field(strict=True, ge=1)


class DecisionRequest(BaseModel):
    outcome: Literal["approved", "denied", "partial"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] | None = None
    document_version: int = Field(ge=1)
