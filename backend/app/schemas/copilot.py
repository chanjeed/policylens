from typing import Annotated

from pydantic import BaseModel, StringConstraints


Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class CopilotRequest(BaseModel):
    question: Question
    previous: Question | None = None
