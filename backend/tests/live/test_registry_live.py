"""Opt-in checks against the public ClinicalTrials.gov v2 API. No credentials are needed.

Run: cd backend && RUN_LIVE_REGISTRY=1 uv run pytest -m live tests/live -v

They assert response shape and invariants, never fixed registry totals. The differential test
re-fetches the same search with an independent minimal traversal (plain httpx, not the
production client) and recomputes counts with the test oracle.
"""

import asyncio
import os
import re
import time

import httpx
import oracle
import pytest
from conftest import ScriptedPlanner, assert_provenance, ids, norm_label, ok, positive_counts, post
from live_support import independent_fetch

from app.registry import ClinicalTrialsClient, RegistryLimits, compile_search
from app.schemas.request import Filters

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.getenv("RUN_LIVE_REGISTRY") != "1", reason="set RUN_LIVE_REGISTRY=1"),
]
NARROW = Filters(
    condition="Pancreatic Cancer", statuses=["RECRUITING"], start_year=1990, end_year=2005
)
MODULES = {
    "identificationModule",
    "statusModule",
    "sponsorCollaboratorsModule",
    "conditionsModule",
    "designModule",
    "armsInterventionsModule",
    "contactsLocationsModule",
}


def client_search(filters: Filters, page_size: int):
    async def go():
        async with httpx.AsyncClient(timeout=30) as http:
            client = ClinicalTrialsClient(
                http, RegistryLimits(page_size=page_size, min_request_interval=1.0)
            )
            return await client.version(), await client.search(
                compile_search(filters, page_size=page_size)
            )

    return asyncio.run(go())


def test_version_shape():
    version, _ = client_search(
        Filters(condition="Pancreatic Cancer", start_year=1990, end_year=1991), 50
    )
    assert re.fullmatch(r"\d+\.\d+\.\d+", version.api_version)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", version.data_timestamp)


def test_small_pages_traverse_completely_and_respect_server_filters():
    _, result = client_search(NARROW, 2)
    unique = {r["protocolSection"]["identificationModule"]["nctId"] for r in result.records}
    assert len(unique) == result.total_count
    assert result.pages == -(-result.total_count // 2) or result.pages >= 1
    for record in result.records:
        protocol = record["protocolSection"]
        assert set(protocol) <= MODULES, set(protocol) - MODULES
        assert re.fullmatch(r"NCT\d{8}", protocol["identificationModule"]["nctId"])
        assert protocol["statusModule"]["overallStatus"] == "RECRUITING"
        year = int(protocol["statusModule"]["startDateStruct"]["date"][:4])
        assert 1990 <= year <= 2005


def test_end_to_end_matches_independent_fetch_and_oracle():
    filters = {
        "condition": "Pancreatic Cancer",
        "statuses": ["RECRUITING"],
        "start_year": 2003,
        "end_year": 2012,
    }
    plan = {"operation": "aggregate", "dimension": "phase", "filters": filters}

    async def make_client():
        return ClinicalTrialsClient(httpx.AsyncClient(timeout=30))

    client = asyncio.run(make_client())
    body = ok(post(ScriptedPlanner(plan), client))
    params = {k: v for k, v in body["meta"]["cohorts"][0]["params"].items()}
    records, pages, total = independent_fetch(params)
    raw_by_id = {r["protocolSection"]["identificationModule"]["nctId"]: r for r in records}
    assert body["meta"]["cohorts"][0]["registry_total"] == total == len(raw_by_id)
    checked = assert_provenance(body, raw_by_id)
    expected = {norm_label(k): v for k, v in oracle.buckets(records, "phase").items()}
    assert positive_counts(body) == expected
    print(f"live differential: {total} studies, {pages} pages, {checked} field witnesses verified")


def test_drug_cohort_includes_biological_records():
    """D-1 regression: an exact pembrolizumab name recorded as BIOLOGICAL is eligible."""
    filters = {"drug_name": "pembrolizumab", "start_year": 2024, "end_year": 2024}
    plan = {"operation": "aggregate", "dimension": "phase", "filters": filters}

    async def make_client():
        return ClinicalTrialsClient(httpx.AsyncClient(timeout=30))

    body = ok(post(ScriptedPlanner(plan), asyncio.run(make_client())))
    time.sleep(2)
    records, _, total = independent_fetch(dict(body["meta"]["cohorts"][0]["params"]))
    raw_by_id = {r["protocolSection"]["identificationModule"]["nctId"]: r for r in records}
    assert_provenance(body, raw_by_id)
    eligible = [r for r in raw_by_id.values() if oracle.eligible(r, filters)]
    assert body["meta"]["cohorts"][0]["eligible_studies"] == len(eligible)

    def biological_only(record):
        items = (
            record["protocolSection"].get("armsInterventionsModule", {}).get("interventions", [])
        )
        types = {
            i.get("type")
            for i in items
            if oracle.key("pembrolizumab")
            in {oracle.key(n) for n in [i.get("name") or "", *(i.get("otherNames") or [])]}
        }
        return types == {"BIOLOGICAL"}

    biological = [r for r in eligible if biological_only(r)]
    assert biological, "fixture expectation: some 2024 records type pembrolizumab as BIOLOGICAL"
    counted = set().union(*(ids(row["citations"]) for row in body["visualization"]["data"]))
    assert {r["protocolSection"]["identificationModule"]["nctId"] for r in biological} <= counted
    print(
        f"pembrolizumab 2024: {total} candidates, {len(eligible)} eligible, "
        f"{len(biological)} BIOLOGICAL-only included"
    )


def test_network_matches_independent_fetch_and_oracle():
    filters = {"condition": "Melanoma", "study_type": "INTERVENTIONAL", "start_year": 2025}
    plan = {"operation": "network", "network": "drug_drug", "filters": filters}

    async def make_client():
        return ClinicalTrialsClient(httpx.AsyncClient(timeout=30))

    body = ok(post(ScriptedPlanner(plan), asyncio.run(make_client())))
    time.sleep(2)
    records, pages, total = independent_fetch(dict(body["meta"]["cohorts"][0]["params"]))
    raw_by_id = {r["protocolSection"]["identificationModule"]["nctId"]: r for r in records}
    assert body["meta"]["cohorts"][0]["registry_total"] == total == len(raw_by_id)
    checked = assert_provenance(body, raw_by_id)
    eligible = [
        r
        for r in raw_by_id.values()
        if r["protocolSection"].get("designModule", {}).get("studyType") == "INTERVENTIONAL"
        and int(r["protocolSection"]["statusModule"]["startDateStruct"]["date"][:4]) >= 2025
    ]
    assert body["meta"]["cohorts"][0]["eligible_studies"] == len(eligible)
    full = {
        frozenset(norm_label(n) for n in pair): m
        for pair, m in oracle.drug_drug_edges(eligible).items()
    }
    drugs = {norm_label(k): v for k, v in oracle.drug_nodes(eligible).items()}
    nodes = {n["id"]: n for n in body["visualization"]["data"]["nodes"]}
    for edge in body["visualization"]["data"]["edges"]:
        pair = frozenset(norm_label(nodes[e]["label"]) for e in (edge["source"], edge["target"]))
        assert {c["nct_id"] for c in edge["citations"]} == full[pair]
    for node in nodes.values():
        assert {c["nct_id"] for c in node["citations"]} == drugs[norm_label(node["label"])]
    assert body["meta"]["graph"]["edges_total"] == len(full)
    print(
        f"live network differential: {total} candidates, {len(eligible)} eligible, {pages} pages, "
        f"{len(full)} edges total, {len(body['visualization']['data']['edges'])} shown, "
        f"{checked} field witnesses verified"
    )
