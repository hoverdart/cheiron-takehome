"""Integrity of the committed example runs (examples/), without network access.

These outputs were produced by the running service; this test does not trust them. It checks
the manifest hashes, the public schema and the provenance invariants that hold without raw data.
"""

import hashlib
import json

import pytest
from conftest import REPO, ids

from app.schemas.request import QueryRequest
from app.schemas.response import QueryResponse

EXAMPLES = REPO / "examples"
MANIFEST = json.loads((EXAMPLES / "manifest.json").read_text())
RUNS = MANIFEST["runs"]


def test_manifest_covers_three_to_five_runs():
    assert 3 <= len(RUNS) <= 5
    assert {r["http_status"] for r in RUNS} == {200}


@pytest.mark.parametrize("run", RUNS, ids=lambda r: r["example"])
def test_example_hash_schema_and_invariants(run):
    raw = (EXAMPLES / run["response"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == run["response_sha256"]
    assert len(raw) == run["response_bytes"]
    QueryRequest.model_validate_json((EXAMPLES / run["request"]).read_text())
    body = json.loads(raw)
    QueryResponse.model_validate(body)
    assert body["meta"]["complete"] is True
    assert body["meta"]["data_timestamp"] == run["data_timestamp"]
    viz = body["visualization"]
    if viz["type"] == "network_graph":
        nodes = {n["id"]: ids(n["citations"]) for n in viz["data"]["nodes"]}
        for edge in viz["data"]["edges"]:
            assert edge["weight"] == len(ids(edge["citations"])) == len(edge["citations"])
            assert ids(edge["citations"]) <= nodes[edge["source"]] & nodes[edge["target"]]
        data = viz["data"]["nodes"]
        weight = "weight"
    else:
        data, weight = viz["data"], "trial_count"
    for datum in data:
        assert datum[weight] == len(ids(datum["citations"])) == len(datum["citations"])
    for cohort in body["meta"]["cohorts"]:
        assert cohort["eligible_studies"] <= cohort["unique_studies"] <= cohort["studies_fetched"]
