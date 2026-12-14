from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, StringConstraints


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
