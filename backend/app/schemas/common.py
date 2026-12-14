from typing import Annotated

from pydantic import StringConstraints


Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
ShortCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
