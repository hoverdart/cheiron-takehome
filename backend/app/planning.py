"""Validate analytical intent and intersect plan filters with caller constraints."""

import json
import re
from dataclasses import dataclass

from pydantic import ValidationError

from .errors import ServiceError
from .interfaces import Planner
from .schemas.plan import Plan, SortOrder
from .schemas.request import Filters, QueryRequest
from .studies import name_key

COMBINATION_REQUEST = re.compile(
    r"\b(?:same (?:trial |study |treatment )?arm|co[- ]?administ\w*|administered together|"
    r"combination (?:stud(?:y|ies)|trials?|regimens?|treatments?|therap(?:y|ies)))\b",
    re.IGNORECASE,
)


class InvalidPlan(ValueError):
    """A schema-valid model answer whose operation and fields are incompatible."""


@dataclass(frozen=True)
class ResolvedCohort:
    id: str
    label: str
    filters: Filters


@dataclass(frozen=True)
class ResolvedPlan:
    plan: Plan
    cohorts: tuple[ResolvedCohort, ...]
    sort: SortOrder | None


def conflict(field: str) -> ServiceError:
    return ServiceError(
        422,
        "AMBIGUOUS_QUERY",
        f"The query and cohort constraints conflict on {field}.",
        f"Which {field.replace('_', ' ')} constraint should the cohort use?",
    )


def intersect_name(left: str | None, right: str | None, field: str) -> str | None:
    if left is not None and right is not None and name_key(left) != name_key(right):
        raise conflict(field)
    return left if left is not None else right


def intersect_options[T: str](left: list[T], right: list[T], field: str) -> list[T]:
    if not left or not right:
        return sorted(set(left or right))
    common = sorted(set(left).intersection(right))
    if not common:
        raise conflict(field)
    return common


def merge_filters(left: Filters, right: Filters) -> Filters:
    """Intersect constraints. Structured names retain precedence for display only."""
    starts = [year for year in (left.start_year, right.start_year) if year is not None]
    ends = [year for year in (left.end_year, right.end_year) if year is not None]
    start, end = max(starts, default=None), min(ends, default=None)
    if start is not None and end is not None and start > end:
        raise conflict("start_year")
    if left.study_type and right.study_type and left.study_type != right.study_type:
        raise conflict("study_type")
    return Filters(
        drug_name=intersect_name(left.drug_name, right.drug_name, "drug_name"),
        condition=intersect_name(left.condition, right.condition, "condition"),
        sponsor=intersect_name(left.sponsor, right.sponsor, "sponsor"),
        country=intersect_name(left.country, right.country, "country"),
        phases=intersect_options(left.phases, right.phases, "phases"),
        statuses=intersect_options(left.statuses, right.statuses, "statuses"),
        start_year=start,
        end_year=end,
        study_type=left.study_type or right.study_type,
    )


def filter_identity(filters: Filters) -> str:
    data = filters.model_dump()
    for field in ("drug_name", "condition", "sponsor", "country"):
        if isinstance(data[field], str):
            data[field] = name_key(data[field])
    return json.dumps(data, sort_keys=True)


def resolve_plan(request: QueryRequest, plan: Plan) -> ResolvedPlan:
    """Reject incompatible shapes before any registry retrieval."""
    if plan.operation in ("clarify", "unsupported"):
        if not plan.clarification:
            raise InvalidPlan("A clarification or unsupported plan must supply clarification text.")
        if (
            any(
                value is not None
                for value in (
                    plan.dimension,
                    plan.network,
                    plan.sort,
                    plan.limit,
                    plan.min_edge_weight,
                )
            )
            or plan.cohorts
        ):
            raise InvalidPlan("A non-executable plan must omit analytical options.")
        if plan.operation == "clarify":
            raise ServiceError(
                422, "AMBIGUOUS_QUERY", "The query needs clarification.", plan.clarification
            )
        raise ServiceError(
            422, "UNSUPPORTED_QUERY", "The requested analysis is outside v1.", plan.clarification
        )
    if plan.clarification is not None:
        raise InvalidPlan("An executable plan must set clarification to null.")
    if plan.operation == "network":
        if (
            plan.network is None
            or any(value is not None for value in (plan.dimension, plan.sort, plan.limit))
            or plan.cohorts
        ):
            raise InvalidPlan(
                "Network plans specify a network kind and one cohort, with no table options."
            )
        if plan.network == "drug_drug" and COMBINATION_REQUEST.search(request.query):
            raise ServiceError(
                422,
                "AMBIGUOUS_QUERY",
                "This service can verify that drugs appear in the same study.",
                "Would you like a study-level drug co-occurrence graph?",
            )
    elif plan.dimension is None or plan.network is not None or plan.min_edge_weight is not None:
        raise InvalidPlan("Table plans specify a dimension and no network options.")
    if plan.operation == "compare" and not 2 <= len(plan.cohorts) <= 3:
        raise InvalidPlan("Compare plans require two or three cohort definitions.")
    if plan.operation != "compare" and plan.cohorts:
        raise InvalidPlan("Only comparison plans can specify a cohort list.")
    if plan.dimension == "start_year" and (plan.limit is not None or plan.sort == "count_desc"):
        raise InvalidPlan("Time series use chronological order and do not accept a category limit.")

    shared = merge_filters(request.filters, plan.filters)
    cohorts = (
        tuple(
            ResolvedCohort(f"c{index}", item.label, merge_filters(shared, item.filters))
            for index, item in enumerate(plan.cohorts, 1)
        )
        if plan.cohorts
        else (ResolvedCohort("c1", "Eligible studies", shared),)
    )
    if len({name_key(cohort.label) for cohort in cohorts}) != len(cohorts):
        raise InvalidPlan("Comparison cohort labels must be distinct.")
    if len({filter_identity(cohort.filters) for cohort in cohorts}) != len(cohorts):
        raise InvalidPlan("Comparison cohorts must differ in at least one filter.")
    sort = plan.sort
    if plan.dimension is not None and sort is None:
        sort = "count_desc" if plan.dimension == "country" else "category_asc"
    return ResolvedPlan(plan, cohorts, sort)


async def make_plan(request: QueryRequest, planner: Planner, reference_year: int) -> ResolvedPlan:
    """Allow one repair for invalid output. Explicit outcomes and provider errors propagate."""
    repair: str | None = None
    for _ in range(2):
        candidate = await planner.propose(request, reference_year=reference_year, repair=repair)
        try:
            plan = Plan.model_validate(candidate)
            return resolve_plan(request, plan)
        except ValidationError:
            repair = (
                "Use valid plan field types and bounds. The previous candidate failed validation."
            )
        except InvalidPlan as error:
            repair = str(error)
    raise ServiceError(
        422,
        "INVALID_PLAN",
        "The planner could not produce a valid analysis plan.",
        "Try specifying a supported comparison, grouping, or relationship.",
    )
