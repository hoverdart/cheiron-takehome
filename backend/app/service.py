"""Orchestrate complete cohorts and build the validated visualization response."""

from collections import Counter
from datetime import UTC, datetime

from pydantic import JsonValue

from .errors import ServiceError
from .interfaces import Planner, Registry, RegistryResult
from .networks import build_network
from .planning import ResolvedCohort, make_plan
from .provenance import CitationBudget, Cohort, MatchedStudy
from .registry import compile_search, record_id, registry_error, scope_error
from .schemas.plan import Plan
from .schemas.request import QueryRequest
from .schemas.response import CohortCoverage, GraphCoverage, Meta, QueryResponse, Visualization
from .studies import Study, eligibility, normalize_study
from .tables import build_table

MAX_CANDIDATES = 7_500


class QueryService:
    def __init__(self, planner: Planner, registry: Registry) -> None:
        self.planner = planner
        self.registry = registry

    async def run(self, request: QueryRequest) -> QueryResponse:
        """Plan, check a consistent retrieval interval, and analyze all matched studies."""
        reference_year = datetime.now(UTC).year
        resolved = await make_plan(request, self.planner, reference_year)
        plan = resolved.plan
        retrieval_start = datetime.now(UTC)
        version = await self.registry.version()

        cohorts = []
        cache: dict[tuple[tuple[str, str | int], ...], RegistryResult] = {}
        known: dict[str, Study] = {}
        candidates = 0
        for cohort in resolved.cohorts:
            params = compile_search(cohort.filters)
            key = tuple(sorted(params.items()))
            if key not in cache:
                cache[key] = await self.registry.search(params)
            result = cache[key]
            candidates += result.total_count
            if candidates > MAX_CANDIDATES:
                raise scope_error("The combined searches exceed the candidate study limit.")
            cohorts.append(make_cohort(cohort, plan, result, params, known))

        if await self.registry.version() != version:
            raise ServiceError(
                502,
                "REGISTRY_CHANGED",
                "ClinicalTrials.gov changed versions during retrieval. Retry the query.",
            )
        retrieval_finished = datetime.now(UTC)

        budget = CitationBudget()
        category_order: list[str] = []
        omitted_categories = 0
        graph: GraphCoverage | None = None
        visualization: Visualization
        if plan.network is not None:
            network = build_network(cohorts[0], plan.network, plan.min_edge_weight or 1, budget)
            visualization = network.spec
            graph = network.coverage
            cohorts[0].coverage.missing_dimension = network.missing
            no_data = not network.spec.data.edges
        else:
            assert plan.dimension is not None and resolved.sort is not None
            table = build_table(
                cohorts, plan.dimension, plan.location_mode, resolved.sort, plan.limit, budget
            )
            visualization = table.spec
            category_order, omitted_categories = table.category_order, table.omitted
            for matched_cohort, missing in zip(cohorts, table.missing, strict=True):
                matched_cohort.coverage.missing_dimension = missing
            no_data = not any(row.trial_count for row in table.spec.data)

        interpretation, warnings = describe(
            plan, cohorts, graph, omitted_categories, reference_year
        )
        return QueryResponse(
            visualization=visualization,
            meta=Meta(
                api_version=version.api_version,
                data_timestamp=version.data_timestamp,
                retrieval_started_at=retrieval_start,
                retrieval_finished_at=retrieval_finished,
                planner_model=self.planner.model,
                interpretation=interpretation,
                counting_rule="Distinct NCT IDs per bucket, cohort, node or edge.",
                dimension=plan.dimension,
                network=plan.network,
                location_mode=plan.location_mode,
                date_mode=plan.date_mode,
                sort=resolved.sort,
                limit=plan.limit,
                time_granularity="year" if plan.dimension == "start_year" else None,
                cohorts=[cohort.coverage for cohort in cohorts],
                category_order=category_order,
                omitted_categories=omitted_categories,
                graph=graph,
                no_data=no_data,
                warnings=warnings,
            ),
        )


def make_cohort(
    cohort: ResolvedCohort,
    plan: Plan,
    result: RegistryResult,
    params: dict[str, str | int],
    known: dict[str, Study],
) -> Cohort:
    """Apply exact record predicates and check identity across pages and cohorts."""
    unique: dict[str, dict[str, JsonValue]] = {}
    if result.pages < 1:
        raise registry_error("The registry returned invalid coverage.")
    for record in result.records:
        nct_id = record_id(record)
        previous = unique.setdefault(nct_id, record)
        if previous != record:
            raise ServiceError(
                502, "REGISTRY_CHANGED", "A registry study has conflicting versions."
            )
    if len(unique) != result.total_count:
        raise ServiceError(
            502, "REGISTRY_CHANGED", "The registry total differs from its unique records."
        )

    matched = []
    date_types: Counter[str] = Counter()
    for nct_id, raw in sorted(unique.items()):
        study = known.get(nct_id)
        if study is not None and study.raw != raw:
            raise ServiceError(502, "REGISTRY_CHANGED", "A study changed between cohort searches.")
        if study is None:
            study = normalize_study(raw)
            known[nct_id] = study
        fields = eligibility(
            study, cohort.filters, location_mode=plan.location_mode, date_mode=plan.date_mode
        )
        if fields is not None:
            matched.append(MatchedStudy(study, fields))
            if plan.dimension == "start_year":
                key = study.date_type or "UNSPECIFIED"
                date_types[key if study.year is not None else "MISSING_DATE"] += 1
    coverage = CohortCoverage(
        id=cohort.id,
        label=cohort.label,
        filters=cohort.filters,
        params=params,
        pages=result.pages,
        registry_total=result.total_count,
        studies_fetched=len(result.records),
        unique_studies=len(unique),
        eligible_studies=len(matched),
        missing_dimension=0,
        start_date_types=dict(sorted(date_types.items())),
    )
    return Cohort(coverage, tuple(matched))


def describe(
    plan: Plan, cohorts: list[Cohort], graph: GraphCoverage | None, omitted: int, year: int
) -> tuple[str, list[str]]:
    warnings = []
    if len(cohorts) > 1:
        warnings.append(
            "A study can belong to multiple comparison cohorts; cohort counts can overlap."
        )
    if any(cohort.coverage.filters.condition for cohort in cohorts):
        warnings.append(
            "Condition membership follows the registry search; submitted labels can differ."
        )
    if any(cohort.coverage.filters.drug_name for cohort in cohorts):
        warnings.append(
            "Drug eligibility requires a recorded DRUG or BIOLOGICAL name or alias among search "
            "candidates."
        )
    if omitted:
        warnings.append(
            "The category display limit was applied after counting all eligible studies."
        )
    if plan.dimension in ("phase", "country", "intervention_type", "drug_name"):
        warnings.append("A study can contribute to multiple categories; their counts can overlap.")
    if plan.dimension == "start_year":
        if plan.date_mode == "recorded":
            warnings.append("Recorded start dates include actual, estimated and unspecified types.")
        if any(
            (cohort.coverage.filters.end_year is None or cohort.coverage.filters.end_year >= year)
            and (
                cohort.coverage.filters.start_year is None
                or cohort.coverage.filters.start_year <= year
            )
            for cohort in cohorts
        ):
            warnings.append(f"The current calendar year ({year}) may be incomplete.")
        return "Group eligible studies by the year of their recorded study start.", warnings
    if plan.dimension == "country":
        if plan.location_mode == "recruiting_site":
            return "Count a study in each country with a site recorded as RECRUITING.", warnings
        return (
            "Count a study in each country with a recorded site, regardless of site status.",
            warnings,
        )
    if graph is not None:
        if (
            graph.edges_below_threshold
            or graph.edges_omitted_by_display_limit
            or graph.nodes_omitted
        ):
            warnings.append("The graph shows qualifying relationships within the display bounds.")
        warnings.append(
            "Each displayed node's weight includes all eligible studies containing that entity."
        )
        if plan.network == "drug_drug":
            warnings.append(
                "Co-occurrence alone cannot establish same-arm use or co-administration."
            )
            return (
                "Link two distinct DRUG or BIOLOGICAL intervention names recorded in one study.",
                warnings,
            )
        return (
            "Link each lead sponsor to the DRUG or BIOLOGICAL intervention names in its eligible "
            "studies.",
            warnings,
        )
    if plan.dimension == "all":
        return "Count distinct studies that meet the cohort constraints.", warnings
    return f"Count eligible studies by recorded {str(plan.dimension).replace('_', ' ')}.", warnings
