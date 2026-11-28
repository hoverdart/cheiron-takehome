"""Independent test oracle for small synthetic datasets.

Written from docs/data-semantics.md and IMPLEMENTATION_PLAN.md without reading the production
analytics modules. It walks raw projected dicts directly and returns
``{bucket label: set of NCT IDs}``. It is deliberately simple and slow; it covers only inputs
the random generator in test_oracle_property.py produces (well-formed records with canonical
labels), so it does not attempt the edge-case rules tested separately.
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from itertools import combinations
from typing import Any

UNKNOWN = "Unknown"
# Documented drug identity (D-1): DRUG or BIOLOGICAL intervention types.
DRUG_TYPES = ("DRUG", "BIOLOGICAL")


def key(name: str) -> str:
    """Documented entity key: NFKC, whitespace collapse, casefold."""
    return " ".join(unicodedata.normalize("NFKC", name).split()).casefold()


def _get(record: dict[str, Any], *path: str) -> Any:
    node: Any = record
    for part in path:
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _id(record: dict[str, Any]) -> str:
    return record["protocolSection"]["identificationModule"]["nctId"]


def _unique(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for record in records:
        seen.setdefault(_id(record), record)
    return list(seen.values())


def _drugs(record: dict[str, Any]) -> set[str]:
    items = _get(record, "protocolSection", "armsInterventionsModule", "interventions") or []
    return {key(i["name"]) for i in items if i.get("type") in DRUG_TYPES and i.get("name")}


def buckets(records: list[dict[str, Any]], dimension: str, *, recruiting_site: bool = False):
    """Distinct studies per bucket for one categorical dimension."""
    out: dict[Any, set[str]] = defaultdict(set)
    for record in _unique(records):
        study = _id(record)
        values: set[Any] = set()
        if dimension == "phase":
            phases = _get(record, "protocolSection", "designModule", "phases")
            values = set(phases) if phases else {UNKNOWN}
        elif dimension == "country":
            sites = _get(record, "protocolSection", "contactsLocationsModule", "locations") or []
            values = {
                s["country"]
                for s in sites
                if s.get("country") and (not recruiting_site or s.get("status") == "RECRUITING")
            }
        elif dimension == "start_year":
            date = _get(record, "protocolSection", "statusModule", "startDateStruct", "date")
            if isinstance(date, str) and len(date) >= 4 and date[:4].isdigit():
                values = {int(date[:4])}
        elif dimension == "intervention_type":
            items = _get(record, "protocolSection", "armsInterventionsModule", "interventions")
            values = {i["type"] for i in items or [] if i.get("type")}
        elif dimension == "drug_name":
            values = _drugs(record)
        elif dimension == "lead_sponsor_class":
            cls = _get(
                record, "protocolSection", "sponsorCollaboratorsModule", "leadSponsor", "class"
            )
            values = {cls or UNKNOWN}
        elif dimension == "lead_sponsor":
            name = _get(
                record, "protocolSection", "sponsorCollaboratorsModule", "leadSponsor", "name"
            )
            values = {name or UNKNOWN}
        elif dimension == "overall_status":
            values = {_get(record, "protocolSection", "statusModule", "overallStatus") or UNKNOWN}
        else:
            raise ValueError(dimension)
        for value in values:
            out[value].add(study)
    return dict(out)


def sponsor_drug_edges(records: list[dict[str, Any]]) -> dict[tuple[str, str], set[str]]:
    out: dict[tuple[str, str], set[str]] = defaultdict(set)
    for record in _unique(records):
        sponsor = _get(
            record, "protocolSection", "sponsorCollaboratorsModule", "leadSponsor", "name"
        )
        if not sponsor:
            continue
        for name in _drugs(record):
            out[(key(sponsor), name)].add(_id(record))
    return dict(out)


def drug_drug_edges(records: list[dict[str, Any]]) -> dict[frozenset[str], set[str]]:
    out: dict[frozenset[str], set[str]] = defaultdict(set)
    for record in _unique(records):
        for left, right in combinations(sorted(_drugs(record)), 2):
            out[frozenset((left, right))].add(_id(record))
    return dict(out)


def drug_nodes(records: list[dict[str, Any]]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for record in _unique(records):
        for name in _drugs(record):
            out[name].add(_id(record))
    return dict(out)


def sponsor_nodes(records: list[dict[str, Any]]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for record in _unique(records):
        sponsor = _get(
            record, "protocolSection", "sponsorCollaboratorsModule", "leadSponsor", "name"
        )
        if sponsor:
            out[key(sponsor)].add(_id(record))
    return dict(out)


def eligible(
    record: dict[str, Any], filters: dict[str, Any], *, date_mode: str = "recorded"
) -> bool:
    """Documented local eligibility (docs/data-semantics.md), restated independently.

    Condition membership is registry-search only, so it is not checked here.
    """
    protocol = record["protocolSection"]
    if filters.get("drug_name"):
        wanted = key(filters["drug_name"])
        items = _get(record, "protocolSection", "armsInterventionsModule", "interventions") or []
        if not any(
            i.get("type") in DRUG_TYPES
            and wanted in {key(n) for n in [i.get("name") or "", *(i.get("otherNames") or [])]}
            for i in items
        ):
            return False
    if filters.get("sponsor"):
        name = _get(record, "protocolSection", "sponsorCollaboratorsModule", "leadSponsor", "name")
        if not name or key(name) != key(filters["sponsor"]):
            return False
    if filters.get("country"):
        sites = _get(record, "protocolSection", "contactsLocationsModule", "locations") or []
        if not any(
            s.get("country") and key(s["country"]) == key(filters["country"]) for s in sites
        ):
            return False
    if filters.get("phases"):
        if not set(_get(record, "protocolSection", "designModule", "phases") or []) & set(
            filters["phases"]
        ):
            return False
    if filters.get("statuses"):
        if (
            _get(record, "protocolSection", "statusModule", "overallStatus")
            not in filters["statuses"]
        ):
            return False
    if filters.get("study_type"):
        if _get(record, "protocolSection", "designModule", "studyType") != filters["study_type"]:
            return False
    start, end = filters.get("start_year"), filters.get("end_year")
    struct = protocol.get("statusModule", {}).get("startDateStruct") or {}
    if date_mode == "actual" and struct.get("type") != "ACTUAL":
        return False
    if start is not None or end is not None:
        date = struct.get("date")
        if not (isinstance(date, str) and date[:4].isdigit()):
            return False
        year = int(date[:4])
        if (start is not None and year < start) or (end is not None and year > end):
            return False
    return True
