"""Opt-in independent replay of the committed example runs against the live registry.

For each example, re-run every cohort search with the independent traversal, then
(1) resolve every cited field against the re-fetched records and (2) recompute every displayed
value with the test oracle from documented rules. Only meaningful while the registry index
timestamp equals the example's data_timestamp; otherwise the test skips.

Run: cd backend && RUN_LIVE_REGISTRY=1 uv run pytest -m live tests/live/test_examples_live.py -s
"""

import json
import os
import time

import httpx
import oracle
import pytest
from conftest import REPO, assert_provenance, ids, norm_label
from live_support import BASE, independent_fetch

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.getenv("RUN_LIVE_REGISTRY") != "1", reason="set RUN_LIVE_REGISTRY=1"),
]
EXAMPLES = REPO / "examples"
RUNS = json.loads((EXAMPLES / "manifest.json").read_text())["runs"]


@pytest.fixture(scope="module")
def live_index():
    return httpx.get(f"{BASE}/version", timeout=30).json()["dataTimestamp"]


def nct(record):
    return record["protocolSection"]["identificationModule"]["nctId"]


@pytest.mark.parametrize("run", RUNS, ids=lambda r: r["example"])
def test_example_replays_and_recomputes(run, live_index):
    body = json.loads((EXAMPLES / run["response"]).read_text())
    if body["meta"]["data_timestamp"] != live_index:
        pytest.skip(f"index moved from {body['meta']['data_timestamp']} to {live_index}")
    meta = body["meta"]
    raw_by_id, cohorts = {}, {}
    for cohort in meta["cohorts"]:
        records, pages, total = independent_fetch(dict(cohort["params"]))
        unique = {nct(r): r for r in records}
        assert total == len(unique) == cohort["registry_total"] == cohort["unique_studies"]
        raw_by_id.update(unique)
        kept = [
            r
            for r in unique.values()
            if oracle.eligible(r, cohort["filters"], date_mode=meta["date_mode"])
        ]
        assert len(kept) == cohort["eligible_studies"], cohort["label"]
        cohorts[cohort["id"]] = kept
        time.sleep(1.5)
    witnesses = assert_provenance(body, raw_by_id)
    viz = body["visualization"]
    if viz["type"] == "network_graph":
        [kept] = cohorts.values()
        edges = (
            oracle.sponsor_drug_edges(kept)
            if meta["network"] == "sponsor_drug"
            else oracle.drug_drug_edges(kept)
        )
        threshold = meta["graph"]["min_edge_weight"]
        nodes = {n["id"]: n for n in viz["data"]["nodes"]}
        for edge in viz["data"]["edges"]:
            ends = [nodes[edge["source"]], nodes[edge["target"]]]
            if meta["network"] == "sponsor_drug":
                ends.sort(key=lambda n: n["entity_type"] != "lead_sponsor")
                key = (oracle.key(ends[0]["label"]), oracle.key(ends[1]["label"]))
            else:
                key = frozenset(oracle.key(n["label"]) for n in ends)
            assert ids(edge["citations"]) == edges[key]
        assert meta["graph"]["edges_total"] == len(edges)
        assert meta["graph"]["edges_below_threshold"] == sum(
            len(m) < threshold for m in edges.values()
        )
        drug_nodes, sponsor_nodes = oracle.drug_nodes(kept), oracle.sponsor_nodes(kept)
        for node in nodes.values():
            source = drug_nodes if node["entity_type"] == "drug" else sponsor_nodes
            assert ids(node["citations"]) == source[oracle.key(node["label"])]
    else:
        recruiting = meta["location_mode"] == "recruiting_site"
        for cohort_id, kept in cohorts.items():
            expected = {
                norm_label(k): v
                for k, v in oracle.buckets(
                    kept, meta["dimension"], recruiting_site=recruiting
                ).items()
            }
            rows = [r for r in viz["data"] if r["cohort_id"] == cohort_id]
            shown = {norm_label(r["category"]): ids(r["citations"]) for r in rows}
            for label, members in shown.items():
                assert members == expected.get(label, set()), (cohort_id, label)
            if meta["limit"] is None and viz["type"] != "time_series":
                assert {k for k, v in shown.items() if v} == set(expected), "no category dropped"
            hidden = [len(v) for k, v in expected.items() if k not in shown]
            if hidden and rows and len(cohorts) == 1:
                assert min(len(v) for v in shown.values()) >= max(hidden), "top-N kept largest"
    print(
        f"{run['example']}: {len(raw_by_id)} studies re-fetched, "
        f"{witnesses} field witnesses verified"
    )
