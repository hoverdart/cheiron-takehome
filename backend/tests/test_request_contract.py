"""Request schema validation through HTTP, per docs/api-contract.md.

Every rejected request must return the stable error envelope with INVALID_REQUEST and must
not reach the planner or the registry.
"""

import pytest
from conftest import FakeRegistry, ScriptedPlanner, error_code, ok, post

PLAN = {"operation": "aggregate", "dimension": "phase", "filters": {"condition": "Asthma"}}
# A plan that adds no conflicting constraint, so structured filters pass through unchanged.
UNFILTERED = {
    "operation": "aggregate",
    "dimension": "phase",
    "filters": {"statuses": ["RECRUITING"]},
}


def rejected(body):
    planner, registry = ScriptedPlanner(PLAN), FakeRegistry()
    response = post(planner, registry, body=body)
    assert response.status_code == 422, response.text
    assert error_code(response) == "INVALID_REQUEST"
    assert planner.calls == [] and registry.searches == [] and registry.version_calls == 0
    return response


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"query": ""},
        {"query": "   \n\t "},
        {"query": "x" * 2001},
        {"query": 123},
        {"query": None},
        {"query": ["phases"]},
        {"query": "phases\x00 of asthma"},
        {"query": "phases\x1b[31m"},
        {"query": "ok", "extra": 1},
        {"query": "ok", "filters": {"drug": "aspirin"}},
        {"query": "ok", "filters": []},
        {"query": "ok", "filters": "drug_name=aspirin"},
    ],
    ids=lambda b: repr(b)[:40],
)
def test_malformed_top_level_requests(body):
    rejected(body)


@pytest.mark.parametrize(
    "filters",
    [
        {"phases": ["PHASE5"]},
        {"phases": ["phase1"]},
        {"phases": "PHASE1"},
        {"phases": ["PHASE1"] * 7},
        {"statuses": ["recruiting"]},
        {"statuses": ["OPEN"]},
        {"study_type": "interventional"},
        {"study_type": "RANDOMIZED"},
        {"start_year": 2020, "end_year": 2019},
        {"start_year": 1899},
        {"end_year": 2101},
        {"start_year": "2020"},
        {"start_year": 2020.0},
        {"start_year": True},
        {"drug_name": ""},
        {"drug_name": "   "},
        {"drug_name": 'pembro"lizumab'},
        {"drug_name": "pembro\\lizumab"},
        {"drug_name": "pembro*"},
        {"drug_name": "pembro?"},
        {"condition": "AREA[Phase]PHASE3"},
        {"condition": "cancer) OR (x"[:0] + "{cancer}"},
        {"sponsor": "＂Pfizer＂"},  # fullwidth quotes NFKC-normalize to '"'
        {"country": "---"},
        {"country": "x" * 201},
        {"drug_name": "aspirin\nOR heparin"},
        {"drug_name": 42},
    ],
    ids=lambda f: repr(f)[:50],
)
def test_invalid_filters(filters):
    rejected({"query": "How are trials distributed across phases?", "filters": filters})


def test_oversized_body_is_rejected_before_parsing():
    response = rejected({"query": "x" * 1000, "filters": {}, "pad": "y" * (70 * 1024)})
    assert "too large" in response.json()["error"]["message"]


def test_non_json_body_is_invalid_request():
    planner, registry = ScriptedPlanner(PLAN), FakeRegistry()
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app(planner=planner, registry=registry)) as client:
        response = client.post(
            "/api/v1/query", content=b"{not json", headers={"content-type": "application/json"}
        )
    assert response.status_code == 422
    assert error_code(response) == "INVALID_REQUEST"
    assert planner.calls == []


@pytest.mark.parametrize(
    "body",
    [
        {"query": "x" * 2000},
        {"query": "  Phases of asthma trials?  "},
        {"query": "Phases for Sjögren’s syndrome — 試験"},
        {"query": "ok", "filters": {}},
        {
            "query": "ok",
            "filters": {
                "drug_name": "Pembrolizumab",
                "condition": "Non-Small Cell Lung Cancer",
                "sponsor": "Merck Sharp & Dohme LLC",
                "country": "Côte d'Ivoire",
                "phases": ["PHASE1", "PHASE2"],
                "statuses": ["RECRUITING"],
                "start_year": 2015,
                "end_year": 2015,
                "study_type": "INTERVENTIONAL",
            },
        },
        {"query": "ok", "filters": {"drug_name": None, "phases": []}},
    ],
    ids=lambda b: repr(b)[:40],
)
def test_valid_requests_reach_the_planner(body):
    planner = ScriptedPlanner(UNFILTERED)
    ok(post(planner, FakeRegistry(), body=body))
    assert len(planner.calls) == 1
    assert planner.calls[0]["request"].query == body["query"].strip()


def test_structured_filter_names_are_whitespace_normalized_before_planning():
    planner = ScriptedPlanner(UNFILTERED)
    body = {"query": "ok", "filters": {"condition": "  Asthma   Bronchial "}}
    ok(post(planner, FakeRegistry(), body=body))
    assert planner.calls[0]["request"].filters.condition == "Asthma Bronchial"
