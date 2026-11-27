"""Allowlisted v2 query compilation and bounded traversal of a registry search."""

import asyncio
import json
import random
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from pydantic import JsonValue, TypeAdapter, ValidationError

from .errors import ServiceError
from .interfaces import RegistryResult, RegistryVersion
from .schemas.request import Filters, literal_term
from .schemas.response import NctId

BASE_URL = "https://clinicaltrials.gov/api/v2"
PAGE_SIZE = 500
FIELDS = (
    "NCTId,BriefTitle,StartDateStruct,OverallStatus,Phase,StudyType,Condition,"
    "Intervention,LeadSponsor,LocationCountry,LocationStatus"
)
NCT_ID = TypeAdapter(NctId)
JSON_OBJECT = TypeAdapter(dict[str, JsonValue])


@dataclass(frozen=True)
class RegistryLimits:
    page_size: int = PAGE_SIZE
    max_pages: int = 50
    max_studies: int = 5_000
    max_page_bytes: int = 4 * 1024 * 1024
    max_cohort_bytes: int = 12 * 1024 * 1024
    attempts: int = 3
    min_request_interval: float = 0.5


DEFAULT_REGISTRY_LIMITS = RegistryLimits()


def scope_error(message: str) -> ServiceError:
    return ServiceError(422, "SCOPE_LIMIT", message, "Try a narrower date range or cohort.")


def registry_error(message: str) -> ServiceError:
    return ServiceError(502, "REGISTRY_ERROR", message)


def compile_search(filters: Filters, *, page_size: int = PAGE_SIZE) -> dict[str, str | int]:
    """Serialize validated names as phrases and build expressions from typed values only."""
    params: dict[str, str | int] = {"fields": FIELDS, "pageSize": page_size, "countTotal": "true"}
    for field, term in (
        ("query.cond", filters.condition),
        ("query.intr", filters.drug_name),
        ("query.spons", filters.sponsor),
    ):
        if term is not None:
            params[field] = f'"{literal_term(term)}"'
    if filters.statuses:
        params["filter.overallStatus"] = "|".join(sorted(set(filters.statuses)))
    clauses = []
    if filters.start_year is not None or filters.end_year is not None:
        start = f"{filters.start_year:04d}-01-01" if filters.start_year is not None else "MIN"
        end = f"{filters.end_year:04d}-12-31" if filters.end_year is not None else "MAX"
        clauses.append(f"AREA[StartDate]RANGE[{start}, {end}]")
    if filters.study_type is not None:
        clauses.append(f"AREA[StudyType]{filters.study_type}")
    if clauses:
        params["filter.advanced"] = " AND ".join(clauses)
    return params


def record_id(record: dict[str, JsonValue]) -> str:
    """Require a registry identifier before a record can contribute to any count."""
    protocol = record.get("protocolSection")
    identification = protocol.get("identificationModule") if isinstance(protocol, dict) else None
    value = identification.get("nctId") if isinstance(identification, dict) else None
    try:
        return NCT_ID.validate_python(value, strict=True)
    except ValidationError:
        raise registry_error("A registry study has an invalid or missing NCT ID.") from None


def retry_delay(attempt: int, retry_after: str | None, *, rate_limited: bool = False) -> float:
    """Interpret either standard Retry-After representation, with a jittered fallback."""
    if retry_after:
        try:
            return float(max(0, int(retry_after)))
        except (ValueError, OverflowError):
            try:
                retry_at = parsedate_to_datetime(retry_after)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=UTC)
                return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    lower, upper = (3.0, 4.0) if rate_limited else (0.15, 0.30)
    return float(2**attempt) * random.uniform(lower, upper)


def invalid_json_constant(_token: str) -> None:
    raise ValueError("The registry response contains a non-JSON numeric constant.")


class ClinicalTrialsClient:
    """Reuse an HTTP connection pool. A search returns only after its last cursor."""

    def __init__(
        self, http: httpx.AsyncClient, limits: RegistryLimits = DEFAULT_REGISTRY_LIMITS
    ) -> None:
        self.http = http
        self.limits = limits
        self.request_gate = asyncio.Lock()
        self.next_request_at = 0.0

    async def _pace(self) -> None:
        """Share the registry request rate across concurrent searches in this process."""
        loop = asyncio.get_running_loop()
        while True:
            async with self.request_gate:
                current = loop.time()
                remaining = self.next_request_at - current
                if remaining <= 0:
                    self.next_request_at = current + self.limits.min_request_interval
                    return
            await asyncio.sleep(remaining)

    async def _defer_requests(self, delay: float) -> None:
        async with self.request_gate:
            earliest = asyncio.get_running_loop().time() + delay
            self.next_request_at = max(self.next_request_at, earliest)

    async def _get(
        self, endpoint: str, params: dict[str, str | int], byte_limit: int
    ) -> tuple[dict[str, Any], int]:
        for attempt in range(self.limits.attempts):
            delay: float | None = None
            try:
                await self._pace()
                async with self.http.stream(
                    "GET",
                    BASE_URL + endpoint,
                    params=params,
                    follow_redirects=False,
                    headers={"Accept-Encoding": "identity"},
                ) as response:
                    status = response.status_code
                    if status == 429 or 500 <= status < 600:
                        delay = retry_delay(
                            attempt, response.headers.get("Retry-After"), rate_limited=status == 429
                        )
                        if status == 429:
                            await self._defer_requests(delay)
                        if attempt + 1 == self.limits.attempts:
                            raise registry_error(
                                f"The registry remained unavailable after retrying (HTTP {status})."
                            )
                    elif status != 200:
                        raise registry_error(f"The registry rejected the search (HTTP {status}).")
                    else:
                        encoding = response.headers.get("Content-Encoding", "identity")
                        if encoding.lower() != "identity":
                            raise registry_error("The registry returned an unexpected encoding.")
                        body = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                            if len(chunk) + len(body) > byte_limit:
                                raise scope_error("The registry response exceeds the byte budget.")
                            body.extend(chunk)
                        try:
                            document = json.loads(body, parse_constant=invalid_json_constant)
                        except (ValueError, RecursionError):
                            raise registry_error("The registry returned malformed JSON.") from None
                        if not isinstance(document, dict):
                            raise registry_error("The registry returned an unexpected JSON shape.")
                        return document, len(body)
            except httpx.TimeoutException:
                if attempt + 1 == self.limits.attempts:
                    raise ServiceError(
                        504, "TIMEOUT", "The registry did not respond in time."
                    ) from None
            except httpx.TransportError:
                if attempt + 1 == self.limits.attempts:
                    raise registry_error("The registry connection failed.") from None
            if attempt + 1 < self.limits.attempts:
                # The outer service deadline cancels even a long upstream Retry-After.
                await asyncio.sleep(delay if delay is not None else retry_delay(attempt, None))
        raise registry_error("The registry remained unavailable after retrying.")

    async def version(self) -> RegistryVersion:
        document, _ = await self._get("/version", {}, 16 * 1024)
        version = document.get("apiVersion")
        stamp = document.get("dataTimestamp")
        if not isinstance(version, str) or not version or not isinstance(stamp, str):
            raise registry_error("The registry version response is incomplete.")
        try:
            datetime.fromisoformat(stamp)
        except ValueError:
            raise registry_error("The registry data timestamp is invalid.") from None
        return RegistryVersion(version, stamp)

    async def search(self, params: dict[str, str | int]) -> RegistryResult:
        records: list[dict[str, JsonValue]] = []
        seen: dict[str, dict[str, JsonValue]] = {}
        cursors: set[str] = set()
        total: int | None = None
        page_params = params.copy()
        remaining_bytes = self.limits.max_cohort_bytes
        for page in range(1, self.limits.max_pages + 1):
            document, size = await self._get(
                "/studies", page_params, min(self.limits.max_page_bytes, remaining_bytes)
            )
            remaining_bytes -= size
            studies = document.get("studies")
            if not isinstance(studies, list) or len(studies) > self.limits.page_size:
                raise registry_error("The registry returned an invalid page of studies.")
            if page == 1:
                count = document.get("totalCount")
                if type(count) is not int or count < 0:
                    raise registry_error("The registry did not return a valid initial total.")
                if count > self.limits.max_studies:
                    raise scope_error("The registry search exceeds the per-cohort study limit.")
                total = count
                page_params.pop("countTotal", None)
            for study in studies:
                try:
                    record = JSON_OBJECT.validate_python(study, strict=True)
                except ValidationError:
                    raise registry_error("The registry returned an invalid study object.") from None
                nct_id = record_id(record)
                previous = seen.setdefault(nct_id, record)
                if previous != record:
                    raise ServiceError(
                        502, "REGISTRY_CHANGED", "A study changed while traversing the registry."
                    )
                records.append(record)
            if len(seen) > self.limits.max_studies:
                raise scope_error("The registry search exceeds the per-cohort study limit.")
            cursor = document.get("nextPageToken")
            if cursor is None:
                if total is None or len(seen) != total:
                    raise ServiceError(
                        502,
                        "REGISTRY_CHANGED",
                        "The completed registry traversal disagrees with its initial study total.",
                    )
                return RegistryResult(tuple(records), page, total)
            if not isinstance(cursor, str) or not cursor or len(cursor) > 4_096:
                raise registry_error("The registry returned an invalid page cursor.")
            if cursor in cursors or not studies:
                raise registry_error("Registry pagination did not advance.")
            cursors.add(cursor)
            page_params["pageToken"] = cursor
        raise scope_error("The registry search exceeds the page limit.")
