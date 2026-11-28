"""Offline implementation smoke checks using explicitly synthetic studies."""

import asyncio
from typing import Any

import httpx

from app.interfaces import RegistryResult, RegistryVersion
from app.main import create_app
from app.schemas.request import QueryRequest
from app.schemas.response import NetworkGraph, QueryResponse

RECRUITING = "RECRUITING"


def fixture(
    index: int,
    year: str,
    phases: list[str],
    countries: list[tuple[str, str]],
    sponsor: str,
    drugs: list[str],
) -> dict[str, Any]:
    return {
        "protocolSection": {
            "identificationModule": {"nctId": f"NCT{index:08}"},
            "statusModule": {
                "overallStatus": RECRUITING,
                "startDateStruct": {"date": year, "type": "ACTUAL"},
            },
            "designModule": {"phases": phases},
            "sponsorCollaboratorsModule": {"leadSponsor": {"name": sponsor}},
            "contactsLocationsModule": {
                "locations": [
                    {"country": country, "status": status}
                    for country, status in countries
                ]
            },
            "armsInterventionsModule": {
                "interventions": [{"name": drug, "type": "DRUG"} for drug in drugs]
            },
        }
    }


RAW = (
    fixture(
        1,
        "2020-03",
        ["PHASE1", "PHASE2"],
        [("US", "COMPLETED"), ("US", "COMPLETED"), ("Canada", RECRUITING)],
        "S1",
        ["X", "Y", "X"],
    ),
    fixture(2, "2020", ["PHASE2"], [("US", RECRUITING)], "S1", ["X", "Z"]),
    fixture(3, "2022-12-31", [], [("Canada", RECRUITING)], "S2", ["Y"]),
)

# Unconstrained plans are refused before retrieval; condition membership is search-only.
SCOPE = {"condition": "Synthetic condition"}

PLANS: dict[str, dict[str, Any]] = {
    "Trend": {
        "operation": "aggregate",
        "dimension": "start_year",
        "filters": {"start_year": 2020, "end_year": 2022},
    },
    "Phases": {"operation": "aggregate", "dimension": "phase", "filters": SCOPE},
    "Compare": {
        "operation": "compare",
        "dimension": "phase",
        "cohorts": [
            {"label": "X", "filters": {"drug_name": "X"}},
            {"label": "Y", "filters": {"drug_name": "Y"}},
        ],
    },
    "Countries": {
        "operation": "aggregate",
        "dimension": "country",
        "filters": {"statuses": [RECRUITING]},
    },
    "Recruiting sites": {
        "operation": "aggregate",
        "dimension": "country",
        "location_mode": "recruiting_site",
        "filters": SCOPE,
    },
    "Sponsors": {"operation": "network", "network": "sponsor_drug", "filters": SCOPE},
    "Drugs": {"operation": "network", "network": "drug_drug", "filters": SCOPE},
    "Drugs in the same arm": {
        "operation": "network",
        "network": "drug_drug",
        "filters": SCOPE,
    },
    "Conflict": {
        "operation": "aggregate",
        "dimension": "phase",
        "filters": {"drug_name": "X"},
    },
    "Repair": {"operation": "aggregate", "dimension": "phase", "filters": SCOPE},
    "Unsupported": {
        "operation": "unsupported",
        "clarification": "Try counting studies.",
    },
}


class StaticPlanner:
    model = "synthetic-smoke"

    async def propose(
        self, request: QueryRequest, *, reference_year: int, repair: str | None = None
    ) -> object:
        if request.query == "Broken" or (request.query == "Repair" and repair is None):
            return {"operation": "incorrect"}
        return PLANS[request.query]


class StaticRegistry:
    calls = 0

    async def version(self) -> RegistryVersion:
        return RegistryVersion("2.0-test", "2020-01-01T00:00:00")

    async def search(self, params: dict[str, str | int]) -> RegistryResult:
        self.calls += 1
        # Exact selection is exercised by the production eligibility layer.
        return RegistryResult((*RAW, RAW[0]), 2, 3)


def chart_counts(response: QueryResponse) -> dict[Any, int]:
    spec = response.visualization
    if isinstance(spec, NetworkGraph):
        labels = {node.id: node.label for node in spec.data.nodes}
        return {
            (labels[edge.source], labels[edge.target]): edge.weight
            for edge in spec.data.edges
        }
    if spec.encoding.series:
        return {(row.series, row.category): row.trial_count for row in spec.data}
    return {row.category: row.trial_count for row in spec.data}


def assert_citations(response: QueryResponse) -> None:
    spec = response.visualization
    data = (
        [*spec.data.nodes, *spec.data.edges]
        if isinstance(spec, NetworkGraph)
        else spec.data
    )
    for datum in data:
        for citation in datum.citations:
            study = RAW[int(citation.nct_id[-1]) - 1]
            assert (
                study["protocolSection"]["identificationModule"]["nctId"]
                == citation.nct_id
            )
            for field in citation.fields:
                value: Any = study
                for part in field.path.split("/")[1:]:
                    key = part.replace("~1", "/").replace("~0", "~")
                    value = value[int(key)] if isinstance(value, list) else value[key]
                assert value == field.value, (citation.nct_id, field.path)


async def check() -> None:
    registry = StaticRegistry()
    app = create_app(planner=StaticPlanner(), registry=registry)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://smoke",
    ) as client:
        assert (await client.get("/healthz")).json() == {"status": "ok"}
        cases = {
            "Trend": {2020: 2, 2021: 0, 2022: 1},
            "Phases": {"PHASE1": 1, "PHASE2": 2, "Unknown": 1},
            "Compare": {
                ("X", "PHASE1"): 1,
                ("X", "PHASE2"): 2,
                ("X", "Unknown"): 0,
                ("Y", "PHASE1"): 1,
                ("Y", "PHASE2"): 1,
                ("Y", "Unknown"): 1,
            },
            "Countries": {"US": 2, "Canada": 2},
            "Recruiting sites": {"US": 1, "Canada": 2},
            "Sponsors": {
                ("S1", "X"): 2,
                ("S1", "Y"): 1,
                ("S1", "Z"): 1,
                ("S2", "Y"): 1,
            },
            "Drugs": {("X", "Y"): 1, ("X", "Z"): 1},
            "Repair": {"PHASE1": 1, "PHASE2": 2, "Unknown": 1},
        }
        for query, expected in cases.items():
            result = await client.post("/api/v1/query", json={"query": query})
            result.raise_for_status()
            response = QueryResponse.model_validate_json(result.content)
            assert chart_counts(response) == expected, (query, chart_counts(response))
            assert response.meta.complete
            assert all(
                c.studies_fetched == 4 and c.unique_studies == 3
                for c in response.meta.cohorts
            )
            assert_citations(response)
        before_errors = registry.calls
        errors = [
            ({"query": " "}, "INVALID_REQUEST"),
            ({"query": "Broken"}, "INVALID_PLAN"),
            ({"query": "Unsupported"}, "UNSUPPORTED_QUERY"),
            ({"query": "Drugs in the same arm"}, "AMBIGUOUS_QUERY"),
            ({"query": "Conflict", "filters": {"drug_name": "Y"}}, "AMBIGUOUS_QUERY"),
        ]
        for request, code in errors:
            result = await client.post("/api/v1/query", json=request)
            assert result.status_code == 422 and result.json()["error"]["code"] == code
        huge = await client.post("/api/v1/query", content=b"x" * (65 * 1024))
        assert (
            huge.status_code == 422
            and huge.json()["error"]["code"] == "INVALID_REQUEST"
        )
        assert registry.calls == before_errors
    print(
        f"{len(cases)} synthetic chart/repair cases, {len(errors) + 1} error cases, liveness passed"
    )


if __name__ == "__main__":
    asyncio.run(check())
