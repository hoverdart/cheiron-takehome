"""Dimension extraction defines bucket identity, order, and exact evidence together."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial
from typing import Literal

from .schemas.plan import Dimension, LocationMode
from .studies import (
    DRUG_TYPES,
    PHASE,
    SPONSOR,
    START,
    STATUS,
    STUDY_TYPE,
    Evidence,
    Path,
    Study,
    display_name,
    name_key,
)

PHASES = ("EARLY_PHASE1", "PHASE1", "PHASE2", "PHASE3", "PHASE4", "NA")


@dataclass(frozen=True)
class Bucket:
    key: str
    label: str | int
    fields: Evidence


@dataclass(frozen=True)
class DimensionSpec:
    label: str
    channel: Literal["nominal", "ordinal", "year"]
    extract: Callable[[Study, LocationMode], Iterable[Bucket]]
    missing: Path | None = None


def named(value: str, fields: Evidence) -> Bucket:
    return Bucket("value:" + name_key(value), display_name(value), fields)


def year_bucket(year: int, fields: Evidence) -> Bucket:
    return Bucket(str(year), year, fields)


def all_studies(study: Study, mode: LocationMode) -> Iterable[Bucket]:
    yield Bucket("all", "All eligible studies", {})


def years(study: Study, mode: LocationMode) -> Iterable[Bucket]:
    if study.year is not None:
        yield year_bucket(study.year, study.evidence(START))


def phases(study: Study, mode: LocationMode) -> Iterable[Bucket]:
    for phase in study.phases:
        yield named(phase, study.evidence(PHASE))


def text_dimension(study: Study, mode: LocationMode, *, attr: str, path: Path) -> Iterable[Bucket]:
    value = getattr(study, attr)
    if isinstance(value, str):
        yield named(value, study.evidence(path))


def intervention_types(study: Study, mode: LocationMode) -> Iterable[Bucket]:
    for entry in study.interventions:
        if entry.kind:
            yield named(entry.kind, study.evidence((*entry.path, "type")))


def drug_names(study: Study, mode: LocationMode) -> Iterable[Bucket]:
    for entry in study.interventions:
        if entry.kind in DRUG_TYPES and entry.name:
            yield named(entry.name, study.evidence((*entry.path, "type"), (*entry.path, "name")))


def countries(study: Study, mode: LocationMode) -> Iterable[Bucket]:
    for site in study.matching_sites(mode):
        if site.country:
            paths = [(*site.path, "country")]
            if mode == "recruiting_site":
                paths.append((*site.path, "status"))
            yield named(site.country, study.evidence(*paths))


DIMENSIONS: dict[Dimension, DimensionSpec] = {
    "all": DimensionSpec("Study cohort", "nominal", all_studies),
    "start_year": DimensionSpec("Study start year", "year", years),
    "phase": DimensionSpec("Trial phase", "ordinal", phases, PHASE),
    "intervention_type": DimensionSpec("Intervention type", "nominal", intervention_types),
    "lead_sponsor_class": DimensionSpec(
        "Lead sponsor class",
        "nominal",
        partial(text_dimension, attr="sponsor_class", path=(*SPONSOR, "class")),
        (*SPONSOR, "class"),
    ),
    "lead_sponsor": DimensionSpec(
        "Lead sponsor",
        "nominal",
        partial(text_dimension, attr="sponsor", path=(*SPONSOR, "name")),
        (*SPONSOR, "name"),
    ),
    "country": DimensionSpec("Country", "nominal", countries),
    "overall_status": DimensionSpec(
        "Overall recruitment status",
        "nominal",
        partial(text_dimension, attr="overall_status", path=STATUS),
        STATUS,
    ),
    "study_type": DimensionSpec(
        "Study type",
        "nominal",
        partial(text_dimension, attr="study_type", path=STUDY_TYPE),
        STUDY_TYPE,
    ),
    "drug_name": DimensionSpec("Recorded drug name", "nominal", drug_names),
}


def unique_buckets(values: Iterable[Bucket]) -> dict[str, Bucket]:
    """One matching record field (or field pair) is sufficient for each per-study bucket."""
    unique: dict[str, Bucket] = {}
    for value in values:
        unique.setdefault(value.key, value)
    return unique
