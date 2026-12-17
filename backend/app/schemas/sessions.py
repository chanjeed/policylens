from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.schemas.common import ShortCode


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: ShortCode
    password: SecretStr | None = Field(default=None, min_length=1, max_length=256)
