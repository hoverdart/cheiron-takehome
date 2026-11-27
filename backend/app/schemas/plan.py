"""Provider-neutral plans. One bounded envelope works with strict JSON Schema providers."""

from typing import Annotated, Literal

from pydantic import Field

from .request import Contract, Filters, Label

Dimension = Literal[
    "all",
    "start_year",
    "phase",
    "intervention_type",
    "lead_sponsor_class",
    "lead_sponsor",
    "country",
    "overall_status",
    "study_type",
    "drug_name",
]
Operation = Literal["aggregate", "compare", "network", "clarify", "unsupported"]
NetworkKind = Literal["sponsor_drug", "drug_drug"]
LocationMode = Literal["any_site", "recruiting_site"]
DateMode = Literal["recorded", "actual"]
SortOrder = Literal["category_asc", "count_desc"]


class CohortPlan(Contract):
    label: Label
    filters: Filters = Field(default_factory=Filters)


class Plan(Contract):
    plan_version: Literal["1"] = "1"
    operation: Operation
    metric: Literal["distinct_study_count"] = "distinct_study_count"
    filters: Filters = Field(default_factory=Filters)
    cohorts: Annotated[list[CohortPlan], Field(max_length=3)] = Field(default_factory=list)
    dimension: Dimension | None = None
    network: NetworkKind | None = None
    location_mode: LocationMode = "any_site"
    date_mode: DateMode = "recorded"
    sort: SortOrder | None = None
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] | None = None
    min_edge_weight: Annotated[int, Field(strict=True, ge=1, le=100)] | None = None
    clarification: Label | None = None
