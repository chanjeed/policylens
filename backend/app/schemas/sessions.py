from pydantic import BaseModel

from app.schemas.common import Reference


class SessionRequest(BaseModel):
    account: Reference
