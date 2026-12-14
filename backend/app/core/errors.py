"""Errors raised by workflow operations."""


class WorkflowError(ValueError):
    def __init__(self, status_code: int, code: str):
        super().__init__(code)
        self.status_code = status_code
        self.code = code
