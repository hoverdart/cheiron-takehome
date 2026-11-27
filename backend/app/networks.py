"""Compute evidence-backed lead sponsor–drug and drug–drug relationships."""

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

from .dimensions import drug_names, named, unique_buckets
from .provenance import CitationBudget, Cohort, Members
from .registry import scope_error
from .schemas.plan import NetworkKind
from .schemas.response import Edge, Entity, GraphCoverage, GraphData, NetworkGraph, Node
from .studies import SPONSOR

NodeKey = tuple[Entity, str]
Pair = tuple[NodeKey, NodeKey]
MAX_DRUGS_PER_STUDY = 24
MAX_NODES = 40
MAX_EDGES = 80


@dataclass(frozen=True)
class NetworkResult:
    spec: NetworkGraph
    coverage: GraphCoverage
    missing: int


def node_id(node: NodeKey) -> str:
    return node[0] + ":" + hashlib.sha256(node[1].encode("utf-8")).hexdigest()


def build_network(
    cohort: Cohort, kind: NetworkKind, threshold: int, budget: CitationBudget
) -> NetworkResult:
    """Node counts reflect the complete cohort. Only endpoints of displayed edges are rendered."""
    members: dict[NodeKey, Members] = defaultdict(dict)
    edges: dict[Pair, Members] = defaultdict(dict)
    labels: dict[NodeKey, str] = {}
    missing = 0
    for match in cohort.studies:
        study = match.study
        drugs = unique_buckets(drug_names(study, "any_site"))
        if len(drugs) > MAX_DRUGS_PER_STUDY:
            raise scope_error("A study exceeds the number of distinct drugs allowed in a graph.")
        drug_keys: list[NodeKey] = [("drug", key) for key in sorted(drugs)]
        for node in drug_keys:
            drug = drugs[node[1]]
            labels.setdefault(node, str(drug.label))
            budget.add(members[node], match, drug.fields)

        if kind == "sponsor_drug":
            if not study.sponsor:
                missing += 1
                continue
            sponsor = named(study.sponsor, study.evidence((*SPONSOR, "name")))
            sponsor_key: NodeKey = ("lead_sponsor", sponsor.key)
            labels.setdefault(sponsor_key, str(sponsor.label))
            budget.add(members[sponsor_key], match, sponsor.fields)
            if not drug_keys:
                missing += 1
            for drug_key in drug_keys:
                budget.add(
                    edges[sponsor_key, drug_key], match, sponsor.fields | drugs[drug_key[1]].fields
                )
        else:
            if len(drug_keys) < 2:
                missing += 1
            for left, right in combinations(drug_keys, 2):
                budget.add(
                    edges[left, right], match, drugs[left[1]].fields | drugs[right[1]].fields
                )

    ranked = sorted(
        (pair for pair in edges if len(edges[pair]) >= threshold),
        key=lambda pair: (-len(edges[pair]), pair),
    )
    nodes: set[NodeKey] = set()
    kept: list[Pair] = []
    for pair in ranked:
        if len(kept) == MAX_EDGES:
            break
        if len(nodes.union(pair)) <= MAX_NODES:
            kept.append(pair)
            nodes.update(pair)
    ids = {key: node_id(key) for key in nodes}
    data = GraphData(
        nodes=[
            Node(
                id=ids[key],
                label=labels[key],
                entity_type=key[0],
                weight=len(members[key]),
                citations=budget.citations(members[key]),
            )
            for key in sorted(nodes)
        ],
        edges=[
            Edge(
                id=f"{ids[left]}--{ids[right]}",
                source=ids[left],
                target=ids[right],
                weight=len(edges[left, right]),
                citations=budget.citations(edges[left, right]),
            )
            for left, right in kept
        ],
    )
    title = (
        "Lead sponsors and recorded drugs"
        if kind == "sponsor_drug"
        else "Recorded drug co-occurrence across studies"
    )
    return NetworkResult(
        NetworkGraph(title=title, data=data),
        GraphCoverage(
            nodes_total=len(members),
            edges_total=len(edges),
            edges_below_threshold=len(edges) - len(ranked),
            edges_omitted_by_display_limit=len(ranked) - len(kept),
            nodes_omitted=len(members) - len(nodes),
            min_edge_weight=threshold,
        ),
        missing,
    )
