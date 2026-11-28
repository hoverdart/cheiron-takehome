"""Differential test: production engine vs the independent oracle on seeded random cohorts.

Each generated dataset is synthetic. Records are repeated at random to emulate a cursor chain
that returns the same study twice. Graph sizes stay under the documented display limits so
that no pruning applies and the full relationship set can be compared.
"""

import random
from typing import Any

import oracle
import pytest
from conftest import (
    MISSING,
    FakeRegistry,
    ScriptedPlanner,
    assert_provenance,
    drug,
    graph,
    ids,
    make_study,
    nct,
    norm_label,
    ok,
    positive_counts,
    post,
)

PHASES = ["EARLY_PHASE1", "PHASE1", "PHASE2", "PHASE3", "PHASE4", "NA"]
COUNTRIES = ["United States", "Canada", "France", "Japan"]
SITE_STATUSES = ["RECRUITING", "NOT_YET_RECRUITING", "COMPLETED", MISSING]
DRUGS = ["Alphamab", "Betanib", "Cetaxel", "Deltaprazole", "Epsilocin", "Fluorovir"]
SPONSORS = [("Sponsor One", "INDUSTRY"), ("Sponsor Two", "OTHER"), ("Sponsor Three", "NIH")]
SEEDS = range(12)


def dataset(seed: int) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    studies = []
    for n in range(rng.randint(5, 30)):
        interventions = [
            drug(rng.choice(DRUGS), kind=rng.choice(["DRUG", "DRUG", "BIOLOGICAL"]))
            for _ in range(rng.randint(0, 4))
        ]
        if rng.random() < 0.3:
            interventions.append(drug("Behavioral Session", kind="BEHAVIORAL"))
        studies.append(
            make_study(
                nct(1000 * seed + n),
                start=rng.choice([f"{rng.randint(2015, 2024)}-0{rng.randint(1, 9)}", MISSING]),
                start_type=rng.choice(["ACTUAL", "ESTIMATED", MISSING]),
                phases=rng.choice([MISSING, *[rng.sample(PHASES, k) for k in (1, 1, 2)]]),
                interventions=interventions,
                sponsor=rng.choice(SPONSORS),
                locations=[
                    (rng.choice(COUNTRIES), rng.choice(SITE_STATUSES))
                    for _ in range(rng.randint(0, 4))
                ],
            )
        )
    repeats = [rng.choice(studies) for _ in range(rng.randint(0, 3))]
    return studies + repeats


def normalized(expected: dict[Any, set[str]]) -> dict[Any, set[str]]:
    return {norm_label(label): members for label, members in expected.items()}


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize(
    "dimension",
    ["phase", "country", "start_year", "intervention_type", "drug_name", "lead_sponsor_class"],
)
def test_tables_match_oracle(seed, dimension):
    records = dataset(seed)
    registry = FakeRegistry(records)
    plan = {"operation": "aggregate", "dimension": dimension, "filters": {"condition": "Synth"}}
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    assert positive_counts(body) == normalized(oracle.buckets(records, dimension))
    unique = len({r["protocolSection"]["identificationModule"]["nctId"] for r in records})
    assert body["meta"]["cohorts"][0]["unique_studies"] == unique
    assert body["meta"]["cohorts"][0]["studies_fetched"] == len(records)


@pytest.mark.parametrize("seed", SEEDS)
def test_recruiting_site_countries_match_oracle(seed):
    records = dataset(seed)
    registry = FakeRegistry(records)
    plan = {
        "operation": "aggregate",
        "dimension": "country",
        "location_mode": "recruiting_site",
        "filters": {"condition": "Synth"},
    }
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    expected = normalized(oracle.buckets(records, "country", recruiting_site=True))
    assert positive_counts(body) == expected


@pytest.mark.parametrize("seed", SEEDS)
def test_drug_drug_network_matches_oracle(seed):
    records = dataset(seed)
    registry = FakeRegistry(records)
    plan = {"operation": "network", "network": "drug_drug", "filters": {"condition": "Synth"}}
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    nodes, edges = graph(body)
    expected_edges = oracle.drug_drug_edges(records)
    got = {
        frozenset(norm_label(n[1]) for n in pair): ids(e["citations"]) for pair, e in edges.items()
    }
    want = {
        frozenset(norm_label(n) for n in pair): members for pair, members in expected_edges.items()
    }
    assert got == want
    endpoints = {name for pair in expected_edges for name in pair}
    expected_nodes = {
        norm_label(name): members
        for name, members in oracle.drug_nodes(records).items()
        if name in endpoints
    }
    assert {label: ids(n["citations"]) for (_, label), n in nodes.items()} == expected_nodes
    assert body["meta"]["graph"]["edges_total"] == len(expected_edges)


@pytest.mark.parametrize("seed", SEEDS)
def test_sponsor_drug_network_matches_oracle(seed):
    records = dataset(seed)
    registry = FakeRegistry(records)
    plan = {"operation": "network", "network": "sponsor_drug", "filters": {"condition": "Synth"}}
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    nodes, edges = graph(body)
    got = {}
    for pair, edge in edges.items():
        kinds = dict(pair)
        got[(kinds["lead_sponsor"], kinds["drug"])] = ids(edge["citations"])
    want = {
        (norm_label(sponsor), norm_label(name)): members
        for (sponsor, name), members in oracle.sponsor_drug_edges(records).items()
    }
    assert got == want
    sponsors = {norm_label(k): v for k, v in oracle.sponsor_nodes(records).items()}
    drugs = {norm_label(k): v for k, v in oracle.drug_nodes(records).items()}
    for (kind, label), node in nodes.items():
        expected = sponsors[label] if kind == "lead_sponsor" else drugs[label]
        assert ids(node["citations"]) == expected, (kind, label)
