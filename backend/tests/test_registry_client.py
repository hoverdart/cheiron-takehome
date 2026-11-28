"""Search compiler and paginated ClinicalTrials.gov client over a mocked HTTP transport.

The transport is the only fake. Expected request parameters come from the verified behavior in
docs/data-semantics.md. Public fixture pages are replayed unchanged except where a test says
it edits a copy to construct a terminal page.
"""

import asyncio
import copy
import json
from typing import Any

import httpx
import pytest
from conftest import (
    REPO,
    ScriptedPlanner,
    assert_provenance,
    make_study,
    nct,
    ok,
    positive_counts,
    post,
)

import app.registry as registry_module
from app.errors import ServiceError
from app.registry import ClinicalTrialsClient, RegistryLimits, compile_search
from app.schemas.request import Filters

PROJECTION = (
    "NCTId,BriefTitle,StartDateStruct,OverallStatus,Phase,StudyType,Condition,"
    "Intervention,LeadSponsor,LocationCountry,LocationStatus"
)
FAST = RegistryLimits(min_request_interval=0)
PUBLIC = REPO / "docs" / "fixtures"


# ---------------------------------------------------------------- compiler


def test_compiler_quotes_terms_and_uses_verified_projection():
    params = compile_search(
        Filters(condition="Pancreatic Cancer", drug_name="Gemcitabine", sponsor="Pfizer")
    )
    assert params["fields"] == PROJECTION
    assert params["countTotal"] == "true"
    assert params["query.cond"] == '"Pancreatic Cancer"'
    assert params["query.intr"] == '"Gemcitabine"'
    assert params["query.spons"] == '"Pfizer"'
    assert "pageToken" not in params


def test_compiler_statuses_are_pipe_separated():
    params = compile_search(Filters(statuses=["RECRUITING", "COMPLETED"]))
    assert set(str(params["filter.overallStatus"]).split("|")) == {"RECRUITING", "COMPLETED"}


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (2020, 2022, "AREA[StartDate]RANGE[2020-01-01, 2022-12-31]"),
        (2025, None, "AREA[StartDate]RANGE[2025-01-01, MAX]"),
        (None, 2010, "AREA[StartDate]RANGE[MIN, 2010-12-31]"),
    ],
)
def test_compiler_year_ranges_cover_whole_years(start, end, expected):
    advanced = str(compile_search(Filters(start_year=start, end_year=end))["filter.advanced"])
    assert expected in advanced


def test_compiler_conjoins_typed_expressions():
    advanced = str(
        compile_search(Filters(start_year=2025, study_type="INTERVENTIONAL"))["filter.advanced"]
    )
    assert "AREA[StudyType]INTERVENTIONAL" in advanced
    assert "AREA[StartDate]RANGE[2025-01-01, MAX]" in advanced
    assert " AND " in advanced


@pytest.mark.parametrize(
    "term",
    [
        "Sjögren's Syndrome",
        "Côte d'Ivoire",
        "Merck Sharp & Dohme LLC",
        "IL-2 (aldesleukin)",
        "癌症",
    ],
)
def test_user_terms_never_enter_advanced_expressions(term):
    params = compile_search(Filters(condition=term, drug_name=term, sponsor=term, country=term))
    for key, value in params.items():
        if key == "filter.advanced":
            assert term not in str(value)
        if key.startswith("query."):
            assert value == f'"{term}"'


@pytest.mark.parametrize("hostile", ['x" OR "y', "AREA[Phase]PHASE3", "x\\", "pembro*"])
def test_compiler_revalidates_terms_that_bypassed_request_validation(hostile):
    unchecked = Filters.model_construct(condition=hostile)
    with pytest.raises((ValueError, ServiceError)):
        compile_search(unchecked)


# ---------------------------------------------------------------- transport harness


def page(studies, token=None, total=None):
    body: dict[str, Any] = {"studies": studies}
    if token is not None:
        body["nextPageToken"] = token
    if total is not None:
        body["totalCount"] = total
    return body


class Server:
    """Scripted registry HTTP endpoint. Each handler item is a body, Response or exception."""

    def __init__(self, script: list[Any]) -> None:
        self.script = list(script)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert self.script, f"unexpected extra request {request.url}"
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, httpx.Response):
            return item
        if callable(item):
            return item(request)
        return httpx.Response(200, json=item)


def run_search(script, params=None, limits=FAST, sleeps=None, monkeypatch=None):
    server = Server(script)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
            client = ClinicalTrialsClient(http, limits)
            return await client.search(params or compile_search(Filters(condition="Synthetic")))

    return asyncio.run(go()), server


@pytest.fixture
def sleeps(monkeypatch):
    """Record backoff sleeps on a virtual clock so pacing logic runs unmodified but instantly.

    Each sleep advances the loop time observed by the client by the requested delay.
    """
    recorded: list[float] = []
    offset = [0.0]
    real_sleep, real_loop = asyncio.sleep, asyncio.get_running_loop

    class VirtualLoop:
        def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
            self._loop = loop

        def time(self) -> float:
            return self._loop.time() + offset[0]

        def __getattr__(self, name: str) -> Any:
            return getattr(self._loop, name)

    async def fake_sleep(delay, *args, **kwargs):
        recorded.append(delay)
        offset[0] += max(0.0, float(delay))
        await real_sleep(0)

    monkeypatch.setattr(registry_module.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(
        registry_module.asyncio, "get_running_loop", lambda: VirtualLoop(real_loop())
    )
    return recorded


def expect_error(script, status, codes, limits=FAST):
    with pytest.raises(ServiceError) as caught:
        run_search(script, limits=limits)
    assert caught.value.status == status, caught.value.message
    assert caught.value.code in codes
    return caught.value


A, B, C = (make_study(nct(i)) for i in (1, 2, 3))


# ---------------------------------------------------------------- pagination


def test_follows_cursor_chain_and_replays_search_params(sleeps):
    result, server = run_search([page([A], "t1", total=3), page([B], "t2"), page([C])])
    assert [r["protocolSection"]["identificationModule"]["nctId"] for r in result.records] == [
        nct(1),
        nct(2),
        nct(3),
    ]
    assert (result.pages, result.total_count) == (3, 3)
    first, *rest = [dict(r.url.params) for r in server.requests]
    assert "pageToken" not in first
    assert [p["pageToken"] for p in rest] == ["t1", "t2"]
    for later in rest:
        assert {k: v for k, v in later.items() if k not in {"pageToken", "countTotal"}} == {
            k: v for k, v in first.items() if k != "countTotal"
        }
    for request in server.requests:
        assert request.url.scheme == "https" and request.url.host == "clinicaltrials.gov"
        assert request.url.path == "/api/v2/studies"


def test_repeated_identical_record_across_pages_is_deduplicated(sleeps):
    result, _ = run_search([page([A, B], "t1", total=3), page([A, C])])
    unique = {r["protocolSection"]["identificationModule"]["nctId"] for r in result.records}
    assert unique == {nct(1), nct(2), nct(3)}
    assert result.total_count == 3


def test_repeated_cursor_is_rejected(sleeps):
    expect_error(
        [page([A], "same", total=3), page([B], "same"), page([C])],
        502,
        {"REGISTRY_ERROR", "REGISTRY_CHANGED"},
    )


def test_conflicting_duplicate_is_rejected(sleeps):
    changed = copy.deepcopy(A)
    changed["protocolSection"]["statusModule"]["overallStatus"] = "COMPLETED"
    expect_error(
        [page([A, B], "t1", total=2), page([changed])], 502, {"REGISTRY_ERROR", "REGISTRY_CHANGED"}
    )


@pytest.mark.parametrize("total", [2, 4, 741])
def test_unique_count_must_match_initial_total(sleeps, total):
    expect_error(
        [page([A, B], "t1", total=total), page([C])], 502, {"REGISTRY_ERROR", "REGISTRY_CHANGED"}
    )


def test_missing_total_on_first_page_is_rejected(sleeps):
    expect_error([page([A])], 502, {"REGISTRY_ERROR"})


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"{not json"),
        httpx.Response(200, content=b'{"studies": [], "totalCount": NaN}'),
        httpx.Response(200, json={"studies": {"a": 1}, "totalCount": 1}),
        httpx.Response(200, json={"totalCount": 0}),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"studies": ["NCT90000001"], "totalCount": 1}),
        httpx.Response(200, json={"studies": [], "totalCount": -1}),
        httpx.Response(200, json={"studies": [], "totalCount": "0"}),
        httpx.Response(200, json={"studies": [A], "totalCount": 1, "nextPageToken": 5}),
    ],
    ids=[
        "syntax",
        "nan",
        "studies-object",
        "no-studies",
        "array",
        "string-study",
        "neg-total",
        "string-total",
        "numeric-token",
    ],
)
def test_malformed_pages_are_registry_errors(sleeps, response):
    expect_error([response], 502, {"REGISTRY_ERROR"})


@pytest.mark.parametrize("bad", ["NCT1", "", None, 7, "NCT9000000A"])
def test_malformed_nct_ids_are_rejected(sleeps, bad):
    record = make_study(nct(1))
    record["protocolSection"]["identificationModule"]["nctId"] = bad
    expect_error([page([record], total=1)], 502, {"REGISTRY_ERROR"})


def test_empty_result_is_complete(sleeps):
    result, server = run_search([page([], total=0)])
    assert (result.records, result.total_count) == ((), 0)
    assert len(server.requests) == 1


# ---------------------------------------------------------------- retries


def test_429_honours_retry_after_then_succeeds(sleeps):
    result, server = run_search(
        [httpx.Response(429, headers={"Retry-After": "3"}), page([A], total=1)]
    )
    assert result.total_count == 1 and len(server.requests) == 2
    assert any(delay >= 3 for delay in sleeps), sleeps


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_transient_5xx_is_retried(sleeps, status):
    result, server = run_search([httpx.Response(status), page([A], total=1)])
    assert result.total_count == 1 and len(server.requests) == 2


@pytest.mark.parametrize("status", [429, 503])
def test_retries_are_bounded(sleeps, status):
    error = expect_error([httpx.Response(status)] * 3, 502, {"REGISTRY_ERROR"})
    assert error.message


def test_retry_count_is_exactly_the_attempt_budget(sleeps):
    server = Server([httpx.Response(503)] * 3)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
            await ClinicalTrialsClient(http, FAST).search(compile_search(Filters(condition="x")))

    with pytest.raises(ServiceError):
        asyncio.run(go())
    assert len(server.requests) == FAST.attempts == 3


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_ordinary_4xx_is_not_retried(sleeps, status):
    server = Server([httpx.Response(status), page([A], total=1)])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
            await ClinicalTrialsClient(http, FAST).search(compile_search(Filters(condition="x")))

    with pytest.raises(ServiceError) as caught:
        asyncio.run(go())
    assert caught.value.status == 502
    assert len(server.requests) == 1


@pytest.mark.parametrize(
    "exc",
    [httpx.ReadTimeout("slow"), httpx.ConnectError("refused"), httpx.RemoteProtocolError("bad")],
    ids=lambda e: type(e).__name__,
)
def test_transport_errors_retry_then_fail_typed(sleeps, exc):
    result, server = run_search([exc, page([A], total=1)])
    assert result.total_count == 1 and len(server.requests) == 2
    if isinstance(exc, httpx.TimeoutException):
        expect_error([exc, exc, exc], 504, {"TIMEOUT"})  # contract: timeout -> 504
    else:
        expect_error([exc, exc, exc], 502, {"REGISTRY_ERROR"})


def test_redirects_are_not_followed(sleeps):
    redirect = httpx.Response(302, headers={"Location": "https://evil.example/api/v2/studies"})
    expect_error([redirect], 502, {"REGISTRY_ERROR"})


def test_cancellation_propagates_during_backoff(monkeypatch):
    started = asyncio.Event()

    async def blocking_sleep(_delay, *args, **kwargs):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(registry_module.asyncio, "sleep", blocking_sleep)
    server = Server([httpx.Response(503), page([A], total=1)])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
            task = asyncio.create_task(
                ClinicalTrialsClient(http, FAST).search(compile_search(Filters(condition="x")))
            )
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(go())
    assert len(server.requests) == 1


# ---------------------------------------------------------------- budgets


def test_page_budget_is_a_scope_error(sleeps):
    limits = RegistryLimits(min_request_interval=0, max_pages=2)
    script = [page([A], "t1", total=3), page([B], "t2"), page([C])]
    expect_error(script, 422, {"SCOPE_LIMIT"}, limits=limits)


def test_study_budget_is_a_scope_error(sleeps):
    limits = RegistryLimits(min_request_interval=0, max_studies=2)
    expect_error([page([A, B], "t1", total=3), page([C])], 422, {"SCOPE_LIMIT"}, limits=limits)


def test_study_budget_fails_fast_from_initial_total(sleeps):
    limits = RegistryLimits(min_request_interval=0, max_studies=2)
    server = Server([page([A], "t1", total=50), page([B], "t2"), page([C])])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
            await ClinicalTrialsClient(http, limits).search(compile_search(Filters(condition="x")))

    with pytest.raises(ServiceError) as caught:
        asyncio.run(go())
    assert caught.value.code == "SCOPE_LIMIT"
    assert len(server.requests) == 1, "a known-oversized total should not traverse the cursor chain"


def test_page_byte_budget(sleeps):
    limits = RegistryLimits(min_request_interval=0, max_page_bytes=2_000)
    big = make_study(nct(1), title="x" * 5_000)
    with pytest.raises(ServiceError) as caught:
        run_search([page([big], total=1)], limits=limits)
    assert caught.value.code in {"SCOPE_LIMIT", "REGISTRY_ERROR"}


def test_cohort_byte_budget(sleeps):
    limits = RegistryLimits(min_request_interval=0, max_page_bytes=10_000, max_cohort_bytes=12_000)
    pages = [
        page(
            [make_study(nct(i), title="y" * 3_000)],
            f"t{i}" if i < 4 else None,
            total=4 if i == 0 else None,
        )
        for i in range(5)
    ]
    with pytest.raises(ServiceError) as caught:
        run_search(pages, limits=limits)
    assert caught.value.code in {"SCOPE_LIMIT", "REGISTRY_ERROR"}


# ---------------------------------------------------------------- version endpoint


def run_version(response):
    server = Server([response])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
            return await ClinicalTrialsClient(http, FAST).version()

    return asyncio.run(go()), server


def test_version_uses_fixed_endpoint_and_parses_public_fixture():
    raw = json.loads((PUBLIC / "version.json").read_text())
    version, server = run_version(httpx.Response(200, json=raw))
    assert (version.api_version, version.data_timestamp) == ("2.0.5", "2026-11-27T10:00:05")
    assert str(server.requests[0].url) == "https://clinicaltrials.gov/api/v2/version"


@pytest.mark.parametrize(
    "body", [{}, {"apiVersion": 2}, {"apiVersion": "2", "dataTimestamp": None}]
)
def test_malformed_version_is_registry_error(body):
    with pytest.raises(ServiceError) as caught:
        run_version(httpx.Response(200, json=body))
    assert caught.value.code == "REGISTRY_ERROR"


# ---------------------------------------------------------------- public fixture replay


def public_pages():
    first = json.loads((PUBLIC / "projected-page-1.json").read_text())
    second = json.loads((PUBLIC / "projected-page-2.json").read_text())
    return first, second


def test_truncated_public_chain_is_not_reported_complete(sleeps):
    """The captured pages have more results; ending the chain early must be an error."""
    first, second = public_pages()
    terminal = {k: v for k, v in second.items() if k != "nextPageToken"}  # edited copy
    expect_error([first, terminal], 502, {"REGISTRY_ERROR", "REGISTRY_CHANGED"})


def test_public_pages_end_to_end_with_real_client(sleeps):
    """Replay captured public pages through the real client, service and analytics.

    Edited copies: totalCount set to 4 and the second page made terminal, so the chain is
    internally consistent. Study objects are unchanged public data from 2026-11-27.
    """
    first, second = public_pages()
    first = {**first, "totalCount": 4}
    second = {k: v for k, v in second.items() if k != "nextPageToken"}
    version = json.loads((PUBLIC / "version.json").read_text())
    server = Server([version, first, second, version])
    raw_by_id = {
        s["protocolSection"]["identificationModule"]["nctId"]: s
        for s in first["studies"] + second["studies"]
    }
    http = httpx.AsyncClient(transport=httpx.MockTransport(server))
    planner = ScriptedPlanner(
        {
            "operation": "aggregate",
            "dimension": "phase",
            "filters": {"condition": "Pancreatic Cancer", "statuses": ["RECRUITING"]},
        }
    )
    body = ok(post(planner, ClinicalTrialsClient(http, FAST)))
    assert assert_provenance(body, raw_by_id) > 0
    # Hand-read from the fixture files: PHASE2 <- NCT07354919, NCT05929885, NCT06483555;
    # PHASE1 <- NCT06483555; NA <- NCT04498767.
    assert positive_counts(body) == {
        "phase1": {"NCT06483555"},
        "phase2": {"NCT07354919", "NCT05929885", "NCT06483555"},
        "na": {"NCT04498767"},
    }
    assert body["meta"]["api_version"] == "2.0.5"
    assert body["meta"]["cohorts"][0]["pages"] == 2
    paths = [r.url.path for r in server.requests]
    assert paths == ["/api/v2/version", "/api/v2/studies", "/api/v2/studies", "/api/v2/version"]


def test_index_change_during_retrieval_is_reported(sleeps):
    first, second = public_pages()
    first = {**first, "totalCount": 4}
    second = {k: v for k, v in second.items() if k != "nextPageToken"}
    before = {"apiVersion": "2.0.5", "dataTimestamp": "2026-11-27T10:00:05"}
    after = {"apiVersion": "2.0.5", "dataTimestamp": "2026-11-28T10:00:05"}
    server = Server([before, first, second, after])
    http = httpx.AsyncClient(transport=httpx.MockTransport(server))
    planner = ScriptedPlanner(
        {"operation": "aggregate", "dimension": "phase", "filters": {"condition": "x"}}
    )
    response = post(planner, ClinicalTrialsClient(http, FAST))
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "REGISTRY_CHANGED"


# ---------------------------------------------------------------- backoff and pacing rules


@pytest.mark.parametrize(("header", "expected"), [("0", 0.0), ("7", 7.0), ("-3", 0.0)])
def test_retry_after_seconds(header, expected):
    assert registry_module.retry_delay(0, header) == expected


def test_retry_after_http_date():
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime

    when = format_datetime(datetime.now(UTC) + timedelta(seconds=30), usegmt=True)
    assert 25 <= registry_module.retry_delay(0, when) <= 30


@pytest.mark.parametrize("header", [None, "", "soon", "1e9999"])
def test_invalid_retry_after_uses_bounded_jitter(header):
    for attempt in range(3):
        assert 0 < registry_module.retry_delay(attempt, header) <= 2**attempt * 0.30
        assert 0 < registry_module.retry_delay(attempt, header, rate_limited=True) <= 2**attempt * 4


def test_requests_are_paced_by_min_interval(sleeps):
    limits = RegistryLimits(min_request_interval=0.5)
    run_search([page([A], "t1", total=3), page([B], "t2"), page([C])], limits=limits)
    # Two gaps of 0.5 s; tiny real elapsed time between requests also counts toward each gap.
    assert len(sleeps) == 2 and all(0.45 <= s <= 0.5 for s in sleeps), sleeps
