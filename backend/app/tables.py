"""Shared distinct-study aggregation for distributions, geography and comparisons."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from .dimensions import DIMENSIONS, PHASES, Bucket, unique_buckets, year_bucket
from .provenance import CitationBudget, Cohort, Members
from .registry import scope_error
from .schemas.plan import Dimension, LocationMode, SortOrder
from .schemas.response import (
    BarChart,
    CategoryChannel,
    GroupedBarChart,
    Row,
    SeriesChannel,
    TableEncoding,
    TimeSeries,
)


@dataclass(frozen=True)
class TableResult:
    spec: BarChart | GroupedBarChart | TimeSeries
    category_order: list[str]
    omitted: int
    missing: list[int]


def category_order(key: str, label: str | int, dimension: Dimension) -> tuple[int, str]:
    if isinstance(label, int):
        return label, key
    if key == "missing":
        return len(PHASES) + 1, key
    if dimension == "phase" and label in PHASES:
        return PHASES.index(label), key
    return len(PHASES), key


def build_table(
    cohorts: list[Cohort],
    dimension: Dimension,
    location_mode: LocationMode,
    order: SortOrder,
    limit: int | None,
    budget: CitationBudget,
) -> TableResult:
    """Aggregate all eligible members before sorting and applying a display limit."""
    definition = DIMENSIONS[dimension]
    labels: dict[str, str | int] = {}
    misses: list[int] = []
    grouped: list[dict[str, Members]] = []
    totals: Counter[str] = Counter()
    for cohort in cohorts:
        members: dict[str, Members] = defaultdict(dict)
        missing = 0
        for match in cohort.studies:
            study = match.study
            values = unique_buckets(definition.extract(study, location_mode))
            if not values:
                missing += 1
                if definition.missing is not None:
                    values["missing"] = Bucket(
                        "missing", "Unknown", study.missing_evidence(definition.missing)
                    )
            for key, bucket in values.items():
                labels.setdefault(key, bucket.label)
                budget.add(members[key], match, bucket.fields)
        filters = cohort.coverage.filters
        if (
            dimension == "start_year"
            and filters.start_year is not None
            and filters.end_year is not None
        ):
            for year in range(filters.start_year, filters.end_year + 1):
                bucket = year_bucket(year, {})
                labels.setdefault(bucket.key, bucket.label)
        totals.update({key: len(value) for key, value in members.items()})
        grouped.append(members)
        misses.append(missing)

    ascending = sorted(labels, key=lambda key: category_order(key, labels[key], dimension))
    if order == "count_desc":
        # Stable sort makes ties follow the dimension's ordinary ordering.
        ascending.sort(key=lambda key: -totals[key])
    keys = ascending[:limit]
    if len(keys) * len(cohorts) > 2_000:
        raise scope_error("The result exceeds the chart row budget.")
    rows = [
        Row(
            datum_id=f"{cohort.coverage.id}:{key}",
            category_key=key,
            category=labels[key],
            cohort_id=cohort.coverage.id,
            series=cohort.coverage.label,
            trial_count=len(studies),
            citations=budget.citations(studies),
        )
        for key in keys
        for cohort, members in zip(cohorts, grouped, strict=True)
        for studies in [members.get(key, {})]
    ]
    is_comparison = len(cohorts) > 1
    title = "Distinct studies"
    if dimension != "all":
        title += f" by {definition.label.lower()}"
    if dimension == "country" and location_mode == "recruiting_site":
        title = "Distinct studies by country with a recruiting site"
    encoding = TableEncoding(
        x=CategoryChannel(type=definition.channel, label=definition.label),
        series=SeriesChannel() if is_comparison else None,
    )
    spec_type = (
        TimeSeries
        if dimension == "start_year"
        else (GroupedBarChart if is_comparison else BarChart)
    )
    return TableResult(
        spec_type(title=title, encoding=encoding, data=rows),
        keys,
        len(labels) - len(keys),
        misses,
    )
