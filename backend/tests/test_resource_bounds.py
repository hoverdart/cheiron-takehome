"""Documented computation budgets and graph display limits (docs/architecture.md).

Oversized scopes must fail with SCOPE_LIMIT rather than silently drop data, and display-limited
graphs must disclose what they omitted while keeping exact counts for what they show.
"""

import itertools

import oracle
from conftest import (
    FakeRegistry,
    ScriptedPlanner,
    assert_provenance,
    drug,
    error_code,
    graph,
    ids,
    make_study,
    nct,
    norm_label,
    ok,
    post,
)

COND = {"condition": "Synthetic Condition"}


def scope_limited(response):
    assert response.status_code == 422, response.text[:300]
    assert error_code(response) == "SCOPE_LIMIT"


def test_candidate_budget_across_cohorts():
    # 3 cohorts x 2,501 distinct candidates = 7,503 > 7,500.
    def route(params):
        term = str(params["query.intr"]).strip('"')
        offset = {"Drug A": 0, "Drug B": 10_000, "Drug C": 20_000}[term]
        return [make_study(nct(offset + i), interventions=[drug(term)]) for i in range(2_501)]

    plan = {
        "operation": "compare",
        "dimension": "phase",
        "cohorts": [
            {"label": d, "filters": {"drug_name": d}} for d in ("Drug A", "Drug B", "Drug C")
        ],
    }
    scope_limited(post(ScriptedPlanner(plan), FakeRegistry(route=route)))


def test_drugs_per_study_guard():
    many = [drug(f"Drug {i:02d}") for i in range(25)]
    plan = {"operation": "network", "network": "drug_drug", "filters": COND}
    scope_limited(
        post(ScriptedPlanner(plan), FakeRegistry([make_study(nct(1), interventions=many)]))
    )
    # 24 distinct drugs (plus a repeated name) is within the documented budget.
    ok_records = [make_study(nct(1), interventions=[*many[:24], many[0]])]
    body = ok(post(ScriptedPlanner(plan), FakeRegistry(ok_records)))
    assert body["meta"]["graph"]["edges_total"] == 24 * 23 // 2


def test_membership_budget():
    # 5,000 studies x 21 distinct countries = 105,000 study-to-bucket memberships > 100,000.
    countries = [(f"Country {i:02d}", "RECRUITING") for i in range(21)]
    records = [make_study(nct(i), locations=countries) for i in range(5_000)]
    plan = {"operation": "aggregate", "dimension": "country", "filters": COND}
    scope_limited(post(ScriptedPlanner(plan), FakeRegistry(records)))


def test_table_row_budget_and_limit():
    records = [make_study(nct(i), sponsor=(f"Sponsor {i:04d}", "OTHER")) for i in range(2_001)]
    plan = {"operation": "aggregate", "dimension": "lead_sponsor", "filters": COND}
    scope_limited(post(ScriptedPlanner(plan), FakeRegistry(records)))
    limited = ok(post(ScriptedPlanner({**plan, "limit": 10}), FakeRegistry(records)))
    assert len(limited["visualization"]["data"]) == 10
    assert limited["meta"]["omitted_categories"] == 1_991


def test_citation_budget_refuses_rather_than_truncating():
    # Each citation repeats the cohort's condition labels; ~3 KiB x 2,500 studies > 6 MiB.
    conditions = [f"Synthetic condition label {i} " + "z" * 300 for i in range(10)]
    records = [make_study(nct(i), conditions=conditions, phases=["PHASE2"]) for i in range(2_500)]
    plan = {"operation": "aggregate", "dimension": "phase", "filters": COND}
    response = post(ScriptedPlanner(plan), FakeRegistry(records))
    scope_limited(response)


def test_graph_display_limits_keep_heaviest_and_disclose():
    # 14 drugs; study k contains a deterministic subset, giving many edges of varied weight.
    names = [f"Drug {chr(65 + i)}" for i in range(14)]
    records = []
    for k in range(60):
        chosen = [n for i, n in enumerate(names) if (k * (i + 3)) % 7 < 3 or i == k % 14]
        records.append(make_study(nct(k), interventions=[drug(n) for n in chosen]))
    plan = {"operation": "network", "network": "drug_drug", "filters": COND}
    registry = FakeRegistry(records)
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    nodes, edges = graph(body)
    full = {
        frozenset(norm_label(n) for n in pair): members
        for pair, members in oracle.drug_drug_edges(records).items()
    }
    meta = body["meta"]["graph"]
    assert len(full) > 80, "fixture must exceed the edge display limit"
    assert len(edges) <= 80 and len(nodes) <= 40
    assert meta["edges_total"] == len(full)
    assert meta["edges_total"] == (
        len(edges) + meta["edges_below_threshold"] + meta["edges_omitted_by_display_limit"]
    )
    assert meta["edges_omitted_by_display_limit"] > 0
    shown = {
        frozenset(label for _, label in pair): ids(e["citations"]) for pair, e in edges.items()
    }
    for pair, members in shown.items():
        assert full[pair] == members, "displayed edges keep their exact full-cohort weight"
    hidden = [len(m) for p, m in full.items() if p not in shown]
    assert min(len(m) for m in shown.values()) >= max(hidden), "pruning keeps the heaviest edges"
    drug_members = {norm_label(k): v for k, v in oracle.drug_nodes(records).items()}
    for (_, label), node in nodes.items():
        assert ids(node["citations"]) == drug_members[label], "node weight is full-cohort"
    assert any(
        "display" in w.casefold() or "omit" in w.casefold() for w in body["meta"]["warnings"]
    )


def test_graph_display_is_deterministic_under_input_order():
    names = [f"Drug {chr(65 + i)}" for i in range(14)]
    records = [
        make_study(nct(k), interventions=[drug(a), drug(b)])
        for k, (a, b) in enumerate(itertools.combinations(names, 2))
    ]
    plan = {"operation": "network", "network": "drug_drug", "filters": COND}
    forward = ok(post(ScriptedPlanner(plan), FakeRegistry(records)))["visualization"]
    backward = ok(post(ScriptedPlanner(plan), FakeRegistry(records[::-1])))["visualization"]
    assert forward == backward


def test_node_display_limit_is_enforced_and_disclosed():
    # 50 disjoint drug pairs: 50 edges (under the 80-edge cap) but 100 nodes (over 40).
    records = [
        make_study(nct(k), interventions=[drug(f"Left {k:02d}"), drug(f"Right {k:02d}")])
        for k in range(50)
    ]
    plan = {"operation": "network", "network": "drug_drug", "filters": COND}
    registry = FakeRegistry(records)
    body = ok(post(ScriptedPlanner(plan), registry))
    assert_provenance(body, registry.served)
    nodes, edges = graph(body)
    meta = body["meta"]["graph"]
    assert len(nodes) <= 40
    assert len(edges) == len(nodes) // 2, "disjoint pairs keep both endpoints"
    assert meta["nodes_total"] == 100 and meta["edges_total"] == 50
    assert meta["nodes_omitted"] == 100 - len(nodes)
    assert meta["edges_omitted_by_display_limit"] == 50 - len(edges)
