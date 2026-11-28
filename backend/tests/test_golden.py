"""Independent golden example from IMPLEMENTATION_PLAN.md section 7, end to end.

Fixture (synthetic, tests/fixtures/synthetic/golden_three.json):

| Study | Start           | Phases         | Sites (country/status)     | Sponsor | Drugs etc. |
|-------|-----------------|----------------|----------------------------|---------|------------|
| A ..1 | 2020-03-15 ACT  | PHASE1, PHASE2 | US/REC, US/REC, Canada/REC | S1 IND  | X, Y, X    |
| B ..2 | 2020-07 EST     | PHASE2         | US/REC                     | S1 IND  | X, Z, PROC |
| C ..3 | 2022-01-10 none | (absent)       | Canada/NOT_YET_RECRUITING  | S2 OTH  | Y          |

S1/S2 are "Sponsor One"/"Sponsor Two"; X/Y/Z are DRUG "Drug X/Y/Z"; PROC is PROCEDURE "Procedure W".
All overall statuses are RECRUITING. Expected values are hand-derived from the documented
counting rules (distinct NCT IDs per bucket) and are written out literally below.
"""

from typing import Any

import pytest
from conftest import (
    FakeRegistry,
    ScriptedPlanner,
    assert_provenance,
    citation_for,
    graph,
    ids,
    ok,
    positive_counts,
    post,
    rows_by_category,
    witnesses,
)
from conftest import norm_label as norm

A, B, C = "NCT90000001", "NCT90000002", "NCT90000003"
COND = {"condition": "Synthetic Condition"}
LOCATION = r"/protocolSection/contactsLocationsModule/locations/(\d+)/(country|status)"
INTERVENTION_NAME = r"/protocolSection/armsInterventionsModule/interventions/(\d+)/name"


def run(golden: list[dict[str, Any]], plan: dict[str, Any], records: Any = None) -> dict:
    registry = FakeRegistry(records if records is not None else golden)
    body = ok(post(ScriptedPlanner(plan), registry))
    assert assert_provenance(body, registry.served) > 0
    return body


def aggregate(dimension: str, **extra: Any) -> dict[str, Any]:
    filters = {**COND, **extra.pop("filters", {})}
    return {"operation": "aggregate", "dimension": dimension, "filters": filters, **extra}


# ---------------------------------------------------------------------------- tables


def test_open_range_years_show_observed_years_only(golden):
    # 2020 <- A (2020-03-15), B (2020-07); 2022 <- C. No explicit range, so no 2021 row.
    body = run(golden, aggregate("start_year"))
    assert body["visualization"]["type"] == "time_series"
    assert body["visualization"]["encoding"]["x"]["type"] == "year"
    assert body["meta"]["time_granularity"] == "year"
    assert positive_counts(body) == {2020: {A, B}, 2022: {C}}
    assert [row["category"] for row in body["visualization"]["data"]] == [2020, 2022]
    for row in body["visualization"]["data"]:
        for citation in row["citations"]:
            [(path, value)] = witnesses(
                citation, r"/protocolSection/statusModule/startDateStruct(/date)?"
            )
            date = value["date"] if path.endswith("Struct") else value
            assert str(date).startswith(str(row["category"]))


def test_closed_range_years_are_zero_filled(golden):
    # Explicit 2020-2022 after complete retrieval: 2021 is a true zero with no citations.
    body = run(golden, aggregate("start_year", filters={"start_year": 2020, "end_year": 2022}))
    rows = rows_by_category(body)
    assert sorted(rows) == [2020, 2021, 2022]
    assert rows[2021]["trial_count"] == 0 and rows[2021]["citations"] == []
    assert positive_counts(body) == {2020: {A, B}, 2022: {C}}


def test_actual_date_mode_keeps_only_actual_starts(golden):
    # Only A has startDateStruct.type == ACTUAL (B is ESTIMATED, C has no type).
    body = run(golden, aggregate("start_year", date_mode="actual"))
    assert positive_counts(body) == {2020: {A}}
    assert body["meta"]["date_mode"] == "actual"


def test_start_date_types_are_reported(golden):
    body = run(golden, aggregate("start_year"))
    types = body["meta"]["cohorts"][0]["start_date_types"]
    assert sum(types.values()) == 3
    assert types.get("ACTUAL") == 1 and types.get("ESTIMATED") == 1


def test_phases_overlap_and_missing_is_unknown(golden):
    # PHASE1 <- A; PHASE2 <- A, B (multi-phase A counts in both); missing phase C -> Unknown.
    body = run(golden, aggregate("phase"))
    assert body["visualization"]["type"] == "bar_chart"
    assert positive_counts(body) == {"phase1": {A}, "phase2": {A, B}, "unknown": {C}}
    order = [row["category_key"] for row in body["visualization"]["data"] if row["trial_count"]]
    labels = [rows_by_category(body)[k]["category_key"] for k in ("phase1", "phase2")]
    assert order.index(labels[0]) < order.index(labels[1]), "ordinal phase ordering"
    for nct_id in (A, B):
        cite = citation_for(rows_by_category(body)["phase2"], nct_id)
        [(_, value)] = witnesses(cite, r"/protocolSection/designModule/phases")
        assert "PHASE2" in value


def test_countries_dedupe_sites_any_site_mode(golden):
    # US <- A (two US sites count once), B; Canada <- A, C (C's site status does not matter).
    body = run(golden, aggregate("country", filters={"statuses": ["RECRUITING"]}))
    assert positive_counts(body) == {"unitedstates": {A, B}, "canada": {A, C}}
    us = rows_by_category(body)["unitedstates"]
    for citation in us["citations"]:
        countries = [v for p, v in witnesses(citation, LOCATION) if p.endswith("country")]
        assert countries and set(countries) == {"United States"}


def test_countries_recruiting_site_mode_requires_same_location(golden):
    # C's only Canada site is NOT_YET_RECRUITING, so C drops out; A's Canada site recruits.
    body = run(
        golden,
        aggregate("country", filters={"statuses": ["RECRUITING"]}, location_mode="recruiting_site"),
    )
    assert body["meta"]["location_mode"] == "recruiting_site"
    assert positive_counts(body) == {"unitedstates": {A, B}, "canada": {A}}
    for row in body["visualization"]["data"]:
        for citation in row["citations"]:
            sites: dict[str, dict[str, Any]] = {}
            for path, value in witnesses(citation, LOCATION):
                index, key = path.rsplit("/", 2)[-2:]
                sites.setdefault(index, {})[key] = value
            assert any(
                site.get("country") == row["category"] and site.get("status") == "RECRUITING"
                for site in sites.values()
            ), f"{citation['nct_id']} lacks a recruiting-site witness for {row['category']}"


def test_intervention_types_count_studies_not_records(golden):
    # DRUG <- A (3 records), B, C; PROCEDURE <- B.
    body = run(golden, aggregate("intervention_type"))
    assert positive_counts(body) == {"drug": {A, B, C}, "procedure": {B}}


def test_sponsor_and_class_dimensions(golden):
    assert positive_counts(run(golden, aggregate("lead_sponsor"))) == {
        "sponsorone": {A, B},
        "sponsortwo": {C},
    }
    assert positive_counts(run(golden, aggregate("lead_sponsor_class"))) == {
        "industry": {A, B},
        "other": {C},
    }


def test_drug_name_dimension(golden):
    # X <- A, B; Y <- A, C; Z <- B. Procedure W is not a drug.
    body = run(golden, aggregate("drug_name"))
    assert positive_counts(body) == {"drugx": {A, B}, "drugy": {A, C}, "drugz": {B}}


def test_all_and_status_and_type_dimensions(golden):
    assert list(positive_counts(run(golden, aggregate("all"))).values()) == [{A, B, C}]
    assert positive_counts(run(golden, aggregate("overall_status"))) == {"recruiting": {A, B, C}}
    assert positive_counts(run(golden, aggregate("study_type"))) == {"interventional": {A, B, C}}


def test_repeated_record_on_second_page_does_not_change_counts(golden):
    body = run(golden, aggregate("phase"), records=[*golden, golden[0]])
    assert positive_counts(body) == {"phase1": {A}, "phase2": {A, B}, "unknown": {C}}
    coverage = body["meta"]["cohorts"][0]
    assert coverage["unique_studies"] == 3
    assert coverage["eligible_studies"] == 3


def test_top_n_is_applied_after_full_aggregation(golden):
    # Ranking by count desc: US 2, Canada 2 (tie). Limit 1 keeps one and reports one omitted.
    body = run(golden, aggregate("country", limit=1, sort="count_desc"))
    assert len(body["visualization"]["data"]) == 1
    assert body["visualization"]["data"][0]["trial_count"] == 2
    assert body["meta"]["omitted_categories"] == 1


@pytest.mark.parametrize("dimension", ["country", "phase", "drug_name", "start_year"])
def test_output_is_independent_of_record_order(golden, dimension):
    forward = run(golden, aggregate(dimension))["visualization"]["data"]
    backward = run(golden, aggregate(dimension), records=list(reversed(golden)))
    assert forward == backward["visualization"]["data"]


# ---------------------------------------------------------------------------- comparison


def drug_route(golden):
    """Registry over-matches: the X search also returns C, which has no Drug X intervention."""

    def route(params):
        term = str(params.get("query.intr", ""))
        if "Drug X" in term:
            return golden  # A, B match exactly; C must be excluded locally
        if "Drug Z" in term:
            return [golden[1]]
        raise AssertionError(f"unexpected search {params}")

    return route


def test_compare_drug_cohorts_by_phase(golden):
    # X cohort: {A, B} (C excluded: no DRUG named X). Z cohort: {B}. B overlaps.
    # PHASE1: X={A}, Z={} ; PHASE2: X={A,B}, Z={B}.
    plan = {
        "operation": "compare",
        "dimension": "phase",
        "cohorts": [
            {"label": "Drug X", "filters": {"drug_name": "Drug X"}},
            {"label": "Drug Z", "filters": {"drug_name": "Drug Z"}},
        ],
    }
    registry = FakeRegistry(route=drug_route(golden))
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    assert body["visualization"]["type"] == "grouped_bar_chart"
    assert body["visualization"]["encoding"]["series"] is not None
    assert positive_counts(body, "Drug X") == {"phase1": {A}, "phase2": {A, B}}
    assert positive_counts(body, "Drug Z") == {"phase2": {B}}
    x_rows, z_rows = rows_by_category(body, "Drug X"), rows_by_category(body, "Drug Z")
    assert set(x_rows) == set(z_rows), "categories must align across cohorts"
    assert z_rows["phase1"]["trial_count"] == 0 and z_rows["phase1"]["citations"] == []
    x_cov, z_cov = body["meta"]["cohorts"]
    assert (x_cov["unique_studies"], x_cov["eligible_studies"]) == (3, 2)
    assert (z_cov["unique_studies"], z_cov["eligible_studies"]) == (1, 1)
    # Cohort membership evidence: each X citation shows a DRUG intervention named Drug X.
    for row in x_rows.values():
        for citation in row["citations"]:
            names = [v for _, v in witnesses(citation, INTERVENTION_NAME)]
            assert "Drug X" in names


def test_compare_inherits_global_filters(golden):
    plan = {
        "operation": "compare",
        "dimension": "phase",
        "filters": {"start_year": 2021},
        "cohorts": [
            {"label": "Drug X", "filters": {"drug_name": "Drug X"}},
            {"label": "Drug Z", "filters": {"drug_name": "Drug Z"}},
        ],
    }
    registry = FakeRegistry(route=drug_route(golden))
    body = ok(post(ScriptedPlanner(plan), registry))
    # Every golden X/Z study started in 2020, so both cohorts are empty after the shared filter.
    assert all(cohort["filters"]["start_year"] == 2021 for cohort in body["meta"]["cohorts"])
    assert all(cohort["eligible_studies"] == 0 for cohort in body["meta"]["cohorts"])
    assert body["meta"]["no_data"] is True
    assert all(row["trial_count"] == 0 for row in body["visualization"]["data"])


# ---------------------------------------------------------------------------- networks


def network(kind: str, **extra: Any) -> dict[str, Any]:
    return {"operation": "network", "network": kind, "filters": COND, **extra}


def test_sponsor_drug_network(golden):
    # Edges: S1-X {A,B}, S1-Y {A}, S1-Z {B}, S2-Y {C}. Nodes: S1 {A,B}, S2 {C}, X {A,B},
    # Y {A,C}, Z {B}. Procedure W is not a drug node.
    body = run(golden, network("sponsor_drug"))
    nodes, edges = graph(body)
    s1, s2 = ("lead_sponsor", "sponsorone"), ("lead_sponsor", "sponsortwo")
    x, y, z = ("drug", "drugx"), ("drug", "drugy"), ("drug", "drugz")
    assert {k: ids(n["citations"]) for k, n in nodes.items()} == {
        s1: {A, B},
        s2: {C},
        x: {A, B},
        y: {A, C},
        z: {B},
    }
    assert {k: ids(e["citations"]) for k, e in edges.items()} == {
        frozenset((s1, x)): {A, B},
        frozenset((s1, y)): {A},
        frozenset((s1, z)): {B},
        frozenset((s2, y)): {C},
    }
    assert all(node["weight"] == len(node["citations"]) for node in nodes.values())
    edge = edges[frozenset((s1, x))]
    for citation in edge["citations"]:
        sponsor = witnesses(
            citation, r"/protocolSection/sponsorCollaboratorsModule/leadSponsor/name"
        )
        assert sponsor == [(sponsor[0][0], "Sponsor One")]
        assert "Drug X" in [v for _, v in witnesses(citation, INTERVENTION_NAME)]
    assert body["meta"]["graph"]["edges_total"] == 4


def test_drug_drug_network_is_unordered_distinct_pairs(golden):
    # A: {X, Y} -> X-Y (X repeated, no X-X). B: {X, Z} -> X-Z. C: {Y} -> no pair. No Y-Z.
    body = run(golden, network("drug_drug"))
    nodes, edges = graph(body)
    x, y, z = ("drug", "drugx"), ("drug", "drugy"), ("drug", "drugz")
    assert {k: ids(e["citations"]) for k, e in edges.items()} == {
        frozenset((x, y)): {A},
        frozenset((x, z)): {B},
    }
    # Node weight is every eligible study containing the drug, including C for Y.
    assert {k: ids(n["citations"]) for k, n in nodes.items()} == {x: {A, B}, y: {A, C}, z: {B}}
    xy = edges[frozenset((x, y))]
    names = {v for _, v in witnesses(citation_for(xy, A), INTERVENTION_NAME)}
    assert {"Drug X", "Drug Y"} <= names, "edge must cite both endpoint entities"
    assert body["meta"]["graph"]["edges_total"] == 2


def test_min_edge_weight_prunes_and_reports(golden):
    # Only S1-X has weight 2. Displayed nodes are its endpoints with full-cohort weights.
    body = run(golden, network("sponsor_drug", min_edge_weight=2))
    nodes, edges = graph(body)
    assert set(edges) == {frozenset((("lead_sponsor", "sponsorone"), ("drug", "drugx")))}
    assert {k: n["weight"] for k, n in nodes.items()} == {
        ("lead_sponsor", "sponsorone"): 2,
        ("drug", "drugx"): 2,
    }
    meta = body["meta"]["graph"]
    assert meta["min_edge_weight"] == 2
    assert meta["edges_total"] == 4
    assert meta["edges_below_threshold"] == 3
    assert meta["nodes_total"] == 5
    assert meta["nodes_omitted"] == 3


def test_count_desc_ranks_by_full_cohort_count():
    # Early records favour Canada (first-N bias); full counts are US 3, Canada 1, Peru 2.
    from conftest import make_study, nct

    records = [
        make_study(nct(1), locations=[("Canada", "RECRUITING")]),
        make_study(nct(2), locations=[("Peru", "RECRUITING")]),
        make_study(nct(3), locations=[("United States", "RECRUITING"), ("Peru", "RECRUITING")]),
        make_study(nct(4), locations=[("United States", "RECRUITING")]),
        make_study(nct(5), locations=[("United States", "RECRUITING")]),
    ]
    full = run(records, aggregate("country"), records=records)
    assert [norm(r["category"]) for r in full["visualization"]["data"]] == [
        "unitedstates",
        "peru",
        "canada",
    ]
    top = run(records, aggregate("country", limit=2), records=records)
    assert [norm(r["category"]) for r in top["visualization"]["data"]] == ["unitedstates", "peru"]
    assert [r["trial_count"] for r in top["visualization"]["data"]] == [3, 2]
    assert top["meta"]["omitted_categories"] == 1
    # Explicit category order for the same data is alphabetical by key.
    asc = run(records, aggregate("country", sort="category_asc"), records=records)
    assert [norm(r["category"]) for r in asc["visualization"]["data"]] == [
        "canada",
        "peru",
        "unitedstates",
    ]
