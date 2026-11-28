"""Validate analytical intent and intersect plan filters with caller constraints."""

import json
import re
from dataclasses import dataclass

from pydantic import ValidationError

from .errors import ServiceError
from .interfaces import Planner
from .schemas.plan import CohortPlan, Plan, SortOrder
from .schemas.request import Filters, QueryRequest
from .studies import name_key

# Study-level co-occurrence cannot answer these, whatever plan the model proposes.
COMBINATION_REQUEST = re.compile(
    r"\b(?:same (?:trial |study |treatment )?arm|co[- ]?administ\w*|administered together|"
    r"(?:given|taken|used|prescribed|dosed) together|co[- ]?prescri\w*|concomitant\w*|"
    r"in combination|combined with|drug combinations?|"
    r"combinations? of (?:drugs|agents|therap(?:y|ies))|"
    r"combination (?:stud(?:y|ies)|trials?|regimens?|treatments?|therap(?:y|ies)))\b",
    re.IGNORECASE,
)
# Year bins use the recorded start date only. A question about another date basis must not be
# answered with start years, so it is refused unless it also explicitly mentions starting.
OTHER_DATE_BASIS = re.compile(
    r"\b(?:complet\w*|finish\w*|ended|end(?:ing)? dates?|(?:first )?posted|posting|"
    r"registered|registration|submitted|submission|results? (?:posted|reported))\b",
    re.IGNORECASE,
)
START_REQUEST = re.compile(
    r"\b(?:start\w*|began|begin\w*|launch\w*|initiat\w*|commenc\w*)\b", re.IGNORECASE
)
# Field names that may appear in repair feedback. Anything else (an invented key) is masked so
# model- or user-controlled text is never echoed back into the prompt.
KNOWN_FIELDS = (
    frozenset(Plan.model_fields)
    | frozenset(CohortPlan.model_fields)
    | frozenset(Filters.model_fields)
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


# A filter that fixes the very bucket being counted (e.g. phase cohorts compared by phase) does not
# say which studies to count, so it is ignored when checking that a plan has a scope. Year ranges,
# countries and drugs are not listed: their breakdowns still show other years, co-located
# countries or co-studied drugs, so they define a meaningful cohort.
DIMENSION_FILTERS: dict[str, tuple[str, ...]] = {
    "phase": ("phases",),
    "lead_sponsor": ("sponsor",),
    "overall_status": ("statuses",),
    "study_type": ("study_type",),
}


def unscoped(filters: Filters, dimension: str | None) -> bool:
    """True when the only constraints on a cohort restate the dimension being counted."""
    ignored = set(DIMENSION_FILTERS.get(dimension or "", ()))
    return filters.model_dump(exclude=ignored) == Filters().model_dump(exclude=ignored)


def validation_feedback(error: ValidationError) -> str:
    """Name each failing field and rule without repeating the candidate's values."""
    problems = set()
    for item in error.errors(include_input=False, include_url=False, include_context=False):
        parts = [
            str(part) if isinstance(part, int) or part in KNOWN_FIELDS else "<unknown field>"
            for part in item["loc"]
        ]
        problems.add(f"{'.'.join(parts) or 'plan'}: {item['msg']}")
    return "Fix these plan fields: " + "; ".join(sorted(problems)[:8])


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
                "Network plans need a network kind and must leave dimension, sort and limit null "
                "and cohorts empty."
            )
        if plan.network == "drug_drug" and COMBINATION_REQUEST.search(request.query):
            raise ServiceError(
                422,
                "AMBIGUOUS_QUERY",
                "This service can verify that drugs appear in the same study.",
                "Would you like a study-level drug co-occurrence graph?",
            )
    elif plan.dimension is None or plan.network is not None or plan.min_edge_weight is not None:
        raise InvalidPlan(
            "Table plans need a dimension and must leave network and min_edge_weight null."
        )
    if plan.operation == "compare" and not 2 <= len(plan.cohorts) <= 3:
        raise InvalidPlan("Compare plans require two or three cohort definitions.")
    if plan.operation != "compare" and plan.cohorts:
        raise InvalidPlan("Only comparison plans can specify a cohort list.")
    if plan.dimension == "start_year" and (plan.limit is not None or plan.sort == "count_desc"):
        raise InvalidPlan("Time series use chronological order and do not accept a category limit.")
    if (
        plan.dimension == "start_year"
        and OTHER_DATE_BASIS.search(request.query)
        and not START_REQUEST.search(request.query)
    ):
        raise ServiceError(
            422,
            "UNSUPPORTED_QUERY",
            "Only recorded study start dates can be grouped by year.",
            "Would you like the number of studies starting each year instead?",
        )

    shared = merge_filters(request.filters, plan.filters)
    cohorts = (
        tuple(
            ResolvedCohort(f"c{index}", item.label, merge_filters(shared, item.filters))
            for index, item in enumerate(plan.cohorts, 1)
        )
        if plan.cohorts
        else (ResolvedCohort("c1", "Eligible studies", shared),)
    )
    if all(unscoped(cohort.filters, plan.dimension) for cohort in cohorts):
        # An unscoped plan would scan the whole registry; ask instead of guessing a scope.
        raise ServiceError(
            422,
            "AMBIGUOUS_QUERY",
            "The question does not say which studies to count.",
            "Which condition, drug, sponsor, country or other filter should define the studies?",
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
        except ValidationError as error:
            repair = validation_feedback(error)
        except InvalidPlan as error:
            repair = str(error)
    raise ServiceError(
        422,
        "INVALID_PLAN",
        "The planner could not produce a valid analysis plan.",
        "Try specifying a supported comparison, grouping, or relationship.",
    )
