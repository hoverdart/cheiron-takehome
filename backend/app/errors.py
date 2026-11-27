"""Expected application failures with public-safe text."""

from .schemas.response import ErrorCode


class ServiceError(Exception):
    def __init__(
        self, status: int, code: ErrorCode, message: str, clarification: str | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.clarification = clarification
