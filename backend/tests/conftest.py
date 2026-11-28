"""Shared offline boundaries, synthetic record builders and provenance checks.

Only the two external boundaries are faked: the planner (model provider) and the registry
(ClinicalTrials.gov). Plan validation, normalization, analytics, provenance and serialization
run as production code, so every count asserted in these tests is computed by the real engine
and compared against hand-derived or independently computed expectations.
"""

from __future__ import annotations

import copy
import json
import re
import socket
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.interfaces import RegistryResult, RegistryVersion
from app.main import create_app

FIXTURES = Path(__file__).parent / "fixtures"
SYNTHETIC = FIXTURES / "synthetic"
REPO = Path(__file__).resolve().parents[2]
MISSING = object()
VERSION = RegistryVersion(api_version="2.0.5-test", data_timestamp="2026-01-01T00:00:00")


# --------------------------------------------------------------------------- offline guard


@pytest.fixture(autouse=True)
def _no_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any non-live test that tries to open a network connection."""
    if request.node.get_closest_marker("live") or request.node.get_closest_marker("live_llm"):
        return

    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("offline test attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


# --------------------------------------------------------------------------- fixtures on disk


def load_synthetic(name: str) -> list[dict[str, Any]]:
    """Return the studies of a labeled synthetic fixture file."""
    payload = json.loads((SYNTHETIC / name).read_text())
    assert payload["_provenance"].startswith("SYNTHETIC"), "fixtures must be labeled"
    return payload["studies"]


@pytest.fixture
def golden() -> list[dict[str, Any]]:
    return load_synthetic("golden_three.json")


# --------------------------------------------------------------------------- record builder


def make_study(
    nct_id: str,
    *,
    start: Any = MISSING,
    start_type: Any = MISSING,
    status: Any = "RECRUITING",
    phases: Any = MISSING,
    study_type: Any = "INTERVENTIONAL",
    conditions: Any = ("Synthetic Condition",),
    interventions: Iterable[Mapping[str, Any]] | Any = (),
    sponsor: Any = ("Sponsor One", "INDUSTRY"),
    locations: Iterable[tuple[Any, Any]] | Any = (),
    title: str | None = None,
) -> dict[str, Any]:
    """Build one raw projected study object. MISSING omits a key; None omits a module.

    ``locations`` items are ``(country, status)`` pairs where MISSING omits that key.
    """
    protocol: dict[str, Any] = {
        "identificationModule": {"nctId": nct_id, "briefTitle": title or f"Synthetic {nct_id}"}
    }
    status_module: dict[str, Any] = {}
    if status is not MISSING:
        status_module["overallStatus"] = status
    if start is not MISSING:
        date: dict[str, Any] = {"date": start}
        if start_type is not MISSING:
            date["type"] = start_type
        status_module["startDateStruct"] = date
    if status_module:
        protocol["statusModule"] = status_module
    if sponsor is not None:
        lead: dict[str, Any] = {}
        if sponsor[0] is not MISSING:
            lead["name"] = sponsor[0]
        if sponsor[1] is not MISSING:
            lead["class"] = sponsor[1]
        protocol["sponsorCollaboratorsModule"] = {"leadSponsor": lead}
    if conditions is not None:
        protocol["conditionsModule"] = {"conditions": list(conditions)}
    design: dict[str, Any] = {}
    if study_type is not MISSING:
        design["studyType"] = study_type
    if phases is not MISSING:
        design["phases"] = list(phases)
    if design:
        protocol["designModule"] = design
    if interventions is not None:
        items = [dict(item) for item in interventions]
        if items:
            protocol["armsInterventionsModule"] = {"interventions": items}
    if locations is not None:
        sites = []
        for country, site_status in locations:
            site: dict[str, Any] = {}
            if site_status is not MISSING:
                site["status"] = site_status
            if country is not MISSING:
                site["country"] = country
            sites.append(site)
        if sites:
            protocol["contactsLocationsModule"] = {"locations": sites}
    return {"protocolSection": protocol}


def drug(name: str, *, kind: str = "DRUG", **extra: Any) -> dict[str, Any]:
    return {"type": kind, "name": name, **extra}


def nct(n: int) -> str:
    return f"NCT{90000000 + n:08d}"


# --------------------------------------------------------------------------- boundaries


class ScriptedPlanner:
    """Return scripted plan candidates in order and record every call.

    The final scripted item repeats. Exceptions are raised; callables are awaited with the
    call keyword arguments so a test can block or inspect inputs.
    """

    model = "scripted-test-planner"

    def __init__(self, *candidates: Any) -> None:
        assert candidates, "script at least one candidate"
        self.candidates = list(candidates)
        self.calls: list[dict[str, Any]] = []

    async def propose(self, request: Any, *, reference_year: int, repair: str | None = None) -> Any:
        call = {"request": request, "reference_year": reference_year, "repair": repair}
        self.calls.append(call)
        item = self.candidates[min(len(self.calls), len(self.candidates)) - 1]
        if isinstance(item, BaseException):
            raise item
        if callable(item):
            return await item(**call)
        return copy.deepcopy(item)


def record_nct(record: Any) -> str | None:
    try:
        return str(record["protocolSection"]["identificationModule"]["nctId"])
    except (KeyError, TypeError):
        return None


class FakeRegistry:
    """Serve raw records without HTTP. ``route`` selects records from compiled params."""

    def __init__(
        self,
        records: Sequence[dict[str, Any]] = (),
        *,
        route: Callable[[dict[str, str | int]], Sequence[dict[str, Any]]] | None = None,
        versions: Sequence[RegistryVersion | BaseException] = (VERSION,),
        pages: int = 1,
        search_error: BaseException | None = None,
    ) -> None:
        self.records = list(records)
        self.route = route
        self.versions = list(versions)
        self.version_calls = 0
        self.pages = pages
        self.search_error = search_error
        self.searches: list[dict[str, str | int]] = []
        self.served: dict[str, dict[str, Any]] = {}

    async def version(self) -> RegistryVersion:
        item = self.versions[min(self.version_calls, len(self.versions) - 1)]
        self.version_calls += 1
        if isinstance(item, BaseException):
            raise item
        return item

    async def search(self, params: dict[str, str | int]) -> RegistryResult:
        self.searches.append(dict(params))
        if self.search_error is not None:
            raise self.search_error
        records = list(self.route(params) if self.route else self.records)
        for record in records:
            key = record_nct(record)
            if key is not None:
                self.served[key] = record
        unique = {record_nct(record) for record in records}
        return RegistryResult(
            records=tuple(copy.deepcopy(records)), pages=self.pages, total_count=len(unique)
        )


def post(
    planner: Any,
    registry: Any,
    query: str = "Synthetic question",
    filters: dict[str, Any] | None = None,
    *,
    body: Any = None,
) -> Any:
    """POST one query through the real FastAPI app with injected boundaries."""
    payload = body if body is not None else {"query": query}
    if body is None and filters is not None:
        payload["filters"] = filters
    with TestClient(create_app(planner=planner, registry=registry)) as client:
        return client.post("/api/v1/query", json=payload)


def ok(response: Any) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    return response.json()


def error_code(response: Any) -> str:
    body = response.json()
    assert set(body) == {"error"}, body
    assert set(body["error"]) == {"code", "message", "request_id", "clarification"}, body
    return str(body["error"]["code"])


# --------------------------------------------------------------------------- reading results


def norm_label(value: Any) -> Any:
    """Compare display labels without depending on capitalisation or spacing choices."""
    if isinstance(value, int):
        return value
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    return re.sub(r"[^0-9a-z]", "", text)


def ids(citations: Iterable[Mapping[str, Any]]) -> set[str]:
    return {citation["nct_id"] for citation in citations}


def rows_by_category(body: Mapping[str, Any], cohort: str | None = None) -> dict[Any, Any]:
    """Map normalized category label to its row for one cohort (default: the only cohort)."""
    rows = body["visualization"]["data"]
    cohorts = {row["cohort_id"] for row in rows}
    if cohort is None:
        assert len(cohorts) <= 1, f"several cohorts: {cohorts}"
    out: dict[Any, Any] = {}
    for row in rows:
        if cohort is not None and row["series"] != cohort and row["cohort_id"] != cohort:
            continue
        key = norm_label(row["category"])
        assert key not in out, f"duplicate category {row['category']!r}"
        out[key] = row
    return out


def positive_counts(body: Mapping[str, Any], cohort: str | None = None) -> dict[Any, set[str]]:
    """Positive rows as {normalized category: cited NCT IDs}. Zero rows must cite nothing."""
    result = {}
    for key, row in rows_by_category(body, cohort).items():
        if row["trial_count"] == 0:
            assert row["citations"] == [], row
        else:
            result[key] = ids(row["citations"])
    return result


def graph(body: Mapping[str, Any]) -> tuple[dict[tuple[str, Any], Any], dict[frozenset, Any]]:
    """Return nodes keyed by (entity_type, label) and edges keyed by endpoint keys."""
    data = body["visualization"]["data"]
    nodes = {(n["entity_type"], norm_label(n["label"])): n for n in data["nodes"]}
    by_id = {n["id"]: (n["entity_type"], norm_label(n["label"])) for n in data["nodes"]}
    assert len(by_id) == len(data["nodes"]), "node IDs must be unique"
    edges = {}
    for edge in data["edges"]:
        key = frozenset((by_id[edge["source"]], by_id[edge["target"]]))
        assert key not in edges, f"duplicate edge {key}"
        edges[key] = edge
    return nodes, edges


# --------------------------------------------------------------------------- provenance


def resolve_pointer(document: Any, pointer: str) -> Any:
    """RFC 6901 JSON Pointer resolution, strict about array indices."""
    assert pointer.startswith("/"), pointer
    current = document
    for token in pointer[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            assert re.fullmatch(r"0|[1-9][0-9]*", token), f"bad index {token!r} in {pointer}"
            current = current[int(token)]
        elif isinstance(current, dict):
            current = current[token]
        else:
            raise AssertionError(f"{pointer} descends into a scalar")
    return current


def same_json(left: Any, right: Any) -> bool:
    """Exact JSON equality, distinguishing 1/True/1.0 and key order-insensitive."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def check_citation(citation: Mapping[str, Any], raw_by_id: Mapping[str, Any]) -> int:
    nct_id = citation["nct_id"]
    assert nct_id in raw_by_id, f"cited {nct_id} was never served by the registry"
    assert citation["url"] == f"https://clinicaltrials.gov/study/{nct_id}"
    paths = [field["path"] for field in citation["fields"]]
    assert len(paths) == len(set(paths)), f"duplicate paths in {nct_id}"
    assert {"path": "/protocolSection/identificationModule/nctId", "value": nct_id} in citation[
        "fields"
    ]
    for field in citation["fields"]:
        actual = resolve_pointer(raw_by_id[nct_id], field["path"])
        assert same_json(actual, field["value"]), (
            f"{nct_id} {field['path']}: cited {field['value']!r} but raw is {actual!r}"
        )
    return len(citation["fields"])


def assert_provenance(body: Mapping[str, Any], raw_by_id: Mapping[str, Any]) -> int:
    """Check every displayed datum against the raw records. Returns field witnesses checked."""
    assert body["schema_version"] == "1.0"
    assert body["meta"]["complete"] is True
    visualization = body["visualization"]
    checked = 0
    if visualization["type"] == "network_graph":
        nodes = visualization["data"]["nodes"]
        edges = visualization["data"]["edges"]
        members = {node["id"]: ids(node["citations"]) for node in nodes}
        assert len(members) == len(nodes)
        pairs = set()
        for edge in edges:
            assert edge["source"] != edge["target"], "self loop"
            assert edge["source"] in members and edge["target"] in members, "dangling edge"
            pair = frozenset((edge["source"], edge["target"]))
            assert pair not in pairs, "duplicate undirected edge"
            pairs.add(pair)
            assert ids(edge["citations"]) <= members[edge["source"]] & members[edge["target"]]
        endpoints = {e["source"] for e in edges} | {e["target"] for e in edges}
        assert set(members) == endpoints, "graph displays only endpoints of retained edges"
        data = [*nodes, *edges]
        weight = "weight"
    else:
        data = visualization["data"]
        weight = "trial_count"
        assert len({row["datum_id"] for row in data}) == len(data)
    for datum in data:
        cited = [citation["nct_id"] for citation in datum["citations"]]
        assert len(cited) == len(set(cited)) == datum[weight], datum.get(
            "id", datum.get("datum_id")
        )
        if datum[weight] == 0:
            assert datum["citations"] == []
        for citation in datum["citations"]:
            checked += check_citation(citation, raw_by_id)
    return checked


def witnesses(citation: Mapping[str, Any], pattern: str) -> list[tuple[str, Any]]:
    """Cited (path, value) pairs whose path fully matches a regular expression."""
    return [(f["path"], f["value"]) for f in citation["fields"] if re.fullmatch(pattern, f["path"])]


def citation_for(datum: Mapping[str, Any], nct_id: str) -> Mapping[str, Any]:
    matches = [c for c in datum["citations"] if c["nct_id"] == nct_id]
    assert len(matches) == 1, f"{nct_id} cited {len(matches)} times"
    return matches[0]
