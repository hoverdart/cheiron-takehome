"""Cross-page and cross-cohort consistency at the Registry protocol boundary, and output guards.

Any Registry implementation can return inconsistent results; the service must refuse them.
The response models must also refuse internally inconsistent visualizations before
serialization.
"""

import copy

import pytest
from conftest import (
    VERSION,
    FakeRegistry,
    ScriptedPlanner,
    assert_provenance,
    drug,
    error_code,
    graph,
    ids,
    make_study,
    nct,
    ok,
    positive_counts,
    post,
)
from pydantic import ValidationError

from app.interfaces import RegistryResult
from app.schemas.response import Citation, Edge, GraphData, Node, Row, SourceValue


class ManualRegistry:
    """Return exactly the RegistryResult a test constructs."""

    def __init__(self, *results: RegistryResult) -> None:
        self.results = list(results)
        self.searches: list[dict] = []

    async def version(self):
        return VERSION

    async def search(self, params):
        self.searches.append(params)
        return self.results[min(len(self.searches), len(self.results)) - 1]


PHASE = {"operation": "aggregate", "dimension": "phase", "filters": {"condition": "x"}}


def compare(*cohort_filters):
    return {
        "operation": "compare",
        "dimension": "phase",
        "cohorts": [{"label": f"C{i}", "filters": f} for i, f in enumerate(cohort_filters)],
    }


def test_conflicting_duplicates_from_registry_are_refused():
    record = make_study(nct(1))
    changed = copy.deepcopy(record)
    changed["protocolSection"]["designModule"]["studyType"] = "OBSERVATIONAL"
    registry = ManualRegistry(RegistryResult((record, changed), 1, 1))
    response = post(ScriptedPlanner(PHASE), registry)
    assert (response.status_code, error_code(response)) == (502, "REGISTRY_CHANGED")


@pytest.mark.parametrize("total", [0, 2, 5])
def test_total_must_equal_unique_records(total):
    registry = ManualRegistry(RegistryResult((make_study(nct(1)),), 1, total))
    response = post(ScriptedPlanner(PHASE), registry)
    assert (response.status_code, error_code(response)) == (502, "REGISTRY_CHANGED")


def test_zero_pages_is_invalid_coverage():
    registry = ManualRegistry(RegistryResult((), 0, 0))
    response = post(ScriptedPlanner(PHASE), registry)
    assert (response.status_code, error_code(response)) == (502, "REGISTRY_ERROR")


def test_study_changing_between_cohort_searches_is_refused():
    first = make_study(nct(1), interventions=[drug("Aspirin"), drug("Heparin")])
    second = copy.deepcopy(first)
    second["protocolSection"]["statusModule"]["overallStatus"] = "COMPLETED"
    registry = ManualRegistry(RegistryResult((first,), 1, 1), RegistryResult((second,), 1, 1))
    plan = compare({"drug_name": "Aspirin"}, {"drug_name": "Heparin"})
    response = post(ScriptedPlanner(plan), registry)
    assert (response.status_code, error_code(response)) == (502, "REGISTRY_CHANGED")


def test_cohorts_differing_only_locally_share_one_search_and_overlap():
    records = [
        make_study(nct(1), phases=["PHASE1"], locations=[("France", "RECRUITING")]),
        make_study(
            nct(2), phases=["PHASE2"], locations=[("France", "RECRUITING"), ("Spain", "RECRUITING")]
        ),
        make_study(nct(3), phases=["PHASE2"], locations=[("Spain", "RECRUITING")]),
    ]
    registry = FakeRegistry(records)
    plan = compare({"condition": "x", "country": "France"}, {"condition": "x", "country": "Spain"})
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    searched = {tuple(sorted(s.items())) for s in registry.searches}
    if len(searched) == 1:
        assert len(registry.searches) == 1, "identical searches are served from the request cache"
    assert positive_counts(body, "C0") == {"phase1": {nct(1)}, "phase2": {nct(2)}}
    assert positive_counts(body, "C1") == {"phase2": {nct(2), nct(3)}}


def test_sponsor_drug_network_with_sponsorless_study():
    records = [
        make_study(nct(1), interventions=[drug("Drug X")]),
        make_study(nct(2), sponsor=None, interventions=[drug("Drug X")]),
    ]
    registry = FakeRegistry(records)
    plan = {"operation": "network", "network": "sponsor_drug", "filters": {"condition": "x"}}
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    nodes, edges = graph(body)
    # Drug node weight counts every eligible study with the drug, including the sponsorless one.
    assert ids(nodes[("drug", "drugx")]["citations"]) == {nct(1), nct(2)}
    assert [ids(e["citations"]) for e in edges.values()] == [{nct(1)}]
    assert body["meta"]["cohorts"][0]["missing_dimension"] == 1


# ---------------------------------------------------------------- output model guards


def citation(n: int) -> Citation:
    return Citation(
        nct_id=nct(n),
        url=f"https://clinicaltrials.gov/study/{nct(n)}",
        fields=[SourceValue(path="/protocolSection/identificationModule/nctId", value=nct(n))],
    )


def test_row_count_must_equal_distinct_citations():
    common = {
        "datum_id": "d",
        "category_key": "k",
        "category": "K",
        "cohort_id": "c",
        "series": "S",
    }
    with pytest.raises(ValidationError):
        Row(**common, trial_count=2, citations=[citation(1)])
    with pytest.raises(ValidationError):
        Row(**common, trial_count=2, citations=[citation(1), citation(1)])
    with pytest.raises(ValidationError):
        Row(**common, trial_count=1, citations=[])


@pytest.mark.parametrize(
    "fields",
    [
        [],
        [{"path": "/protocolSection/identificationModule/nctId", "value": "NCT00000001"}],
        [{"path": "/derivedSection/x", "value": 1}],
        [
            {"path": "/protocolSection/identificationModule/nctId", "value": "NCT90000001"},
            {"path": "/protocolSection/identificationModule/nctId", "value": "NCT90000001"},
        ],
    ],
)
def test_citation_must_carry_its_own_id_and_unique_paths(fields):
    with pytest.raises(ValidationError):
        Citation(nct_id=nct(1), url=f"https://clinicaltrials.gov/study/{nct(1)}", fields=fields)


def test_citation_url_must_be_the_public_record():
    with pytest.raises(ValidationError):
        Citation(nct_id=nct(1), url="https://evil.example/NCT90000001", fields=citation(1).fields)


def node(node_id: str, *members: int) -> Node:
    return Node(
        id=node_id,
        label=node_id,
        entity_type="drug",
        weight=len(members),
        citations=[citation(m) for m in members],
    )


def edge(source: str, target: str, *members: int) -> Edge:
    return Edge(
        id=f"{source}-{target}",
        source=source,
        target=target,
        weight=len(members),
        citations=[citation(m) for m in members],
    )


@pytest.mark.parametrize(
    "edges",
    [
        [edge("a", "missing", 1)],
        [edge("a", "a", 1)],
        [edge("a", "b", 1), edge("b", "a", 1)],
        [edge("a", "b", 3)],
    ],
    ids=["dangling", "self-loop", "duplicate-pair", "edge-study-not-in-node"],
)
def test_graph_rejects_invalid_edges(edges):
    with pytest.raises(ValidationError):
        GraphData(nodes=[node("a", 1, 2), node("b", 1)], edges=edges)


def test_citations_carry_a_witness_for_every_active_filter():
    record = make_study(
        nct(1),
        start="2021-04",
        start_type="ACTUAL",
        status="RECRUITING",
        phases=["PHASE2"],
        sponsor=("Sponsor Q", "OTHER"),
        interventions=[drug("Other Drug"), drug("MK-1", otherNames=["Brandname"])],
        locations=[("Chile", "COMPLETED"), ("Peru", "RECRUITING")],
    )
    filters = {
        "condition": "Synthetic Condition",
        "drug_name": "brandname",
        "sponsor": "sponsor q",
        "country": "Peru",
        "phases": ["PHASE2"],
        "statuses": ["RECRUITING"],
        "start_year": 2020,
        "end_year": 2022,
        "study_type": "INTERVENTIONAL",
    }
    plan = {"operation": "aggregate", "dimension": "lead_sponsor_class", "filters": filters}
    registry = FakeRegistry([record])
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    [row] = body["visualization"]["data"]
    cited = {f["path"]: f["value"] for f in row["citations"][0]["fields"]}
    expected = {
        "/protocolSection/conditionsModule/conditions": ["Synthetic Condition"],
        "/protocolSection/statusModule/overallStatus": "RECRUITING",
        "/protocolSection/designModule/studyType": "INTERVENTIONAL",
        "/protocolSection/designModule/phases": ["PHASE2"],
        "/protocolSection/sponsorCollaboratorsModule/leadSponsor/name": "Sponsor Q",
        "/protocolSection/sponsorCollaboratorsModule/leadSponsor/class": "OTHER",
        "/protocolSection/armsInterventionsModule/interventions/1/otherNames": ["Brandname"],
        "/protocolSection/armsInterventionsModule/interventions/1/type": "DRUG",
        "/protocolSection/contactsLocationsModule/locations/1/country": "Peru",
    }
    for path, value in expected.items():
        assert cited.get(path) == value, path
    start = cited.get("/protocolSection/statusModule/startDateStruct")
    assert start == {"date": "2021-04", "type": "ACTUAL"}
