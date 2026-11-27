"""Injectable planner and registry boundaries for offline API and contract checks."""

from dataclasses import dataclass
from typing import Protocol

from pydantic import JsonValue

from .schemas.request import QueryRequest


class Planner(Protocol):
    model: str

    async def propose(
        self, request: QueryRequest, *, reference_year: int, repair: str | None = None
    ) -> object:
        """Return a plan candidate, which the service validates independently."""
        ...


@dataclass(frozen=True)
class RegistryVersion:
    api_version: str
    data_timestamp: str


@dataclass(frozen=True)
class RegistryResult:
    records: tuple[dict[str, JsonValue], ...]
    pages: int
    total_count: int


class Registry(Protocol):
    async def version(self) -> RegistryVersion: ...
    async def search(self, params: dict[str, str | int]) -> RegistryResult: ...
