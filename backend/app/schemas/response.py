"""Visualization and provenance contracts consumed by clients without analytics code."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, StringConstraints, model_validator

from .plan import DateMode, Dimension, LocationMode, NetworkKind, SortOrder
from .request import Contract, Filters

NctId = Annotated[str, StringConstraints(pattern=r"^NCT[0-9]{8}$")]
Count = Annotated[int, Field(strict=True, ge=0)]
Entity = Literal["drug", "lead_sponsor"]


class SourceValue(Contract):
    path: Annotated[str, StringConstraints(pattern=r"^/protocolSection/")]
    value: JsonValue


class Citation(Contract):
    nct_id: NctId
    url: str
    fields: Annotated[list[SourceValue], Field(min_length=1)]

    @model_validator(mode="after")
    def validate_record(self) -> Self:
        if self.url != f"https://clinicaltrials.gov/study/{self.nct_id}":
            raise ValueError("Citation URL must point to its public study")
        paths = {field.path for field in self.fields}
        if len(paths) != len(self.fields):
            raise ValueError("Citation paths must be unique within a study")
        if not any(
            field.path == "/protocolSection/identificationModule/nctId"
            and field.value == self.nct_id
            for field in self.fields
        ):
            raise ValueError("Citation must preserve the registry NCT ID")
        return self


def check_count(count: int, citations: list[Citation]) -> None:
    if len(citations) != count or len({citation.nct_id for citation in citations}) != count:
        raise ValueError("Count must equal the number of distinct contributing studies")


class Row(Contract):
    datum_id: str
    category_key: str
    category: str | int
    cohort_id: str
    series: str
    trial_count: Count
    citations: list[Citation]

    @model_validator(mode="after")
    def validate_count(self) -> Self:
        check_count(self.trial_count, self.citations)
        return self


class Node(Contract):
    id: str
    label: str
    entity_type: Entity
    weight: Count
    citations: list[Citation]

    @model_validator(mode="after")
    def validate_count(self) -> Self:
        check_count(self.weight, self.citations)
        return self


class Edge(Contract):
    id: str
    source: str
    target: str
    weight: Count
    citations: list[Citation]

    @model_validator(mode="after")
    def validate_count(self) -> Self:
        check_count(self.weight, self.citations)
        return self


class GraphData(Contract):
    nodes: list[Node]
    edges: list[Edge]

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        node_ids = [node.id for node in self.nodes]
        members = {node.id: {c.nct_id for c in node.citations} for node in self.nodes}
        edge_ids = {edge.id for edge in self.edges}
        pairs = {tuple(sorted((edge.source, edge.target))) for edge in self.edges}
        if len(members) != len(node_ids) or len(edge_ids) != len(self.edges):
            raise ValueError("Graph IDs must be unique")
        if len(pairs) != len(self.edges):
            raise ValueError("Graph pairs must be unique")
        for edge in self.edges:
            if (
                edge.source == edge.target
                or edge.source not in members
                or edge.target not in members
            ):
                raise ValueError("Graph edges must connect two different existing nodes")
            if (
                not {c.nct_id for c in edge.citations}
                <= members[edge.source] & members[edge.target]
            ):
                raise ValueError("Every edge study must also support both endpoint nodes")
        return self


class CategoryChannel(Contract):
    field: Literal["category"] = "category"
    type: Literal["nominal", "ordinal", "year"]
    label: str


class CountChannel(Contract):
    field: Literal["trial_count"] = "trial_count"
    type: Literal["quantitative"] = "quantitative"
    label: Literal["Distinct studies"] = "Distinct studies"


class SeriesChannel(Contract):
    field: Literal["series"] = "series"
    type: Literal["nominal"] = "nominal"
    label: Literal["Cohort"] = "Cohort"


class TableEncoding(Contract):
    x: CategoryChannel
    y: CountChannel = Field(default_factory=CountChannel)
    series: SeriesChannel | None = None


class GraphEncoding(Contract):
    node_id: Literal["id"] = "id"
    node_label: Literal["label"] = "label"
    node_group: Literal["entity_type"] = "entity_type"
    node_weight: Literal["weight"] = "weight"
    edge_source: Literal["source"] = "source"
    edge_target: Literal["target"] = "target"
    edge_weight: Literal["weight"] = "weight"


class TableSpec(Contract):
    title: str
    encoding: TableEncoding
    data: list[Row]

    @model_validator(mode="after")
    def validate_rows(self) -> Self:
        if len({row.datum_id for row in self.data}) != len(self.data):
            raise ValueError("Table datum IDs must be unique")
        if len({(row.category_key, row.cohort_id) for row in self.data}) != len(self.data):
            raise ValueError("Each category/cohort pair must be unique")
        if any(
            isinstance(row.category, int) != (self.encoding.x.type == "year") for row in self.data
        ):
            raise ValueError("Category values must match the x channel")
        return self


class BarChart(TableSpec):
    type: Literal["bar_chart"] = "bar_chart"


class GroupedBarChart(TableSpec):
    type: Literal["grouped_bar_chart"] = "grouped_bar_chart"


class TimeSeries(TableSpec):
    type: Literal["time_series"] = "time_series"


class NetworkGraph(Contract):
    type: Literal["network_graph"] = "network_graph"
    title: str
    encoding: GraphEncoding = Field(default_factory=GraphEncoding)
    data: GraphData


Visualization = Annotated[
    BarChart | GroupedBarChart | TimeSeries | NetworkGraph, Field(discriminator="type")
]


class CohortCoverage(Contract):
    id: str
    label: str
    filters: Filters
    params: dict[str, str | int]
    pages: Count
    registry_total: Count
    studies_fetched: Count
    unique_studies: Count
    eligible_studies: Count
    missing_dimension: Count
    start_date_types: dict[str, Count] = Field(default_factory=dict)


class GraphCoverage(Contract):
    nodes_total: Count
    edges_total: Count
    edges_below_threshold: Count
    edges_omitted_by_display_limit: Count
    nodes_omitted: Count
    min_edge_weight: Count


class Meta(Contract):
    source: Literal["clinicaltrials.gov"] = "clinicaltrials.gov"
    endpoint: Literal["https://clinicaltrials.gov/api/v2/studies"] = (
        "https://clinicaltrials.gov/api/v2/studies"
    )
    api_version: str
    data_timestamp: str
    retrieval_started_at: datetime
    retrieval_finished_at: datetime
    planner_model: str
    complete: Literal[True] = True
    unit: Literal["distinct_studies"] = "distinct_studies"
    interpretation: str
    counting_rule: str
    dimension: Dimension | None
    network: NetworkKind | None
    location_mode: LocationMode
    date_mode: DateMode
    sort: SortOrder | None
    limit: Count | None
    time_granularity: Literal["year"] | None = None
    cohorts: Annotated[list[CohortCoverage], Field(min_length=1, max_length=3)]
    category_order: list[str] = Field(default_factory=list)
    omitted_categories: Count = 0
    graph: GraphCoverage | None = None
    no_data: bool
    warnings: list[str] = Field(default_factory=list)


class QueryResponse(Contract):
    schema_version: Literal["1.0"] = "1.0"
    visualization: Visualization
    meta: Meta


ErrorCode = Literal[
    "INVALID_REQUEST",
    "INVALID_PLAN",
    "AMBIGUOUS_QUERY",
    "UNSUPPORTED_QUERY",
    "SCOPE_LIMIT",
    "REGISTRY_ERROR",
    "REGISTRY_CHANGED",
    "PLANNER_UNAVAILABLE",
    "TIMEOUT",
    "BUSY",
    "INTERNAL_ERROR",
]


class ErrorBody(Contract):
    code: ErrorCode
    message: str
    request_id: str
    clarification: str | None = None


class ErrorResponse(Contract):
    error: ErrorBody


class HealthResponse(Contract):
    status: Literal["ok"] = "ok"
