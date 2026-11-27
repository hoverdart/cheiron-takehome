"""Capture unmodified live v1 responses and audit every citation against the same index."""

import argparse
import asyncio
import hashlib
import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

import httpx
from pydantic import JsonValue

from app.registry import ClinicalTrialsClient, record_id
from app.schemas.response import Citation, NetworkGraph, QueryResponse

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Example:
    slug: str
    query: str
    chart: str
    scopes: tuple[dict[str, Any], ...]
    network: str | None = None
    min_edge_weight: int | None = None
    location_mode: str = "any_site"


EXAMPLES = (
    Example(
        "01-start-years",
        "How many pembrolizumab studies have a recorded start year of 2022 or later? "
        "Group by start year and include estimates.",
        "time_series",
        ({"drug_name": "pembrolizumab", "start_year": 2022},),
    ),
    Example(
        "02-phases",
        "How are ulcerative colitis interventional studies starting since 2023 "
        "distributed across phases?",
        "bar_chart",
        (
            {
                "condition": "ulcerative colitis",
                "study_type": "INTERVENTIONAL",
                "start_year": 2023,
            },
        ),
    ),
    Example(
        "03-compare-phases",
        "Compare trial phases for pembrolizumab versus nivolumab trials starting since 2024.",
        "grouped_bar_chart",
        (
            {"drug_name": "pembrolizumab", "start_year": 2024},
            {"drug_name": "nivolumab", "start_year": 2024},
        ),
    ),
    Example(
        "04-recruiting-countries",
        "Which countries have the most pancreatic cancer trials with overall status RECRUITING "
        "and a recorded start since 2025?",
        "bar_chart",
        (
            {
                "condition": "pancreatic cancer",
                "statuses": ["RECRUITING"],
                "start_year": 2025,
            },
        ),
    ),
    Example(
        "05-sponsor-drug-network",
        "Show a network linking lead sponsors and drugs in interventional melanoma trials "
        "starting since 2025. Include edges supported by at least two studies.",
        "network_graph",
        (
            {
                "condition": "melanoma",
                "study_type": "INTERVENTIONAL",
                "start_year": 2025,
            },
        ),
        "sponsor_drug",
        2,
    ),
)


def check_scope(example: Example, response: QueryResponse) -> None:
    meta = response.meta
    assert response.visualization.type == example.chart
    assert (
        meta.complete
        and not meta.no_data
        and meta.location_mode == example.location_mode
    )
    assert meta.date_mode == "recorded", (example.slug, meta.date_mode)
    assert meta.network == example.network
    if example.min_edge_weight is not None:
        assert (
            meta.graph is not None
            and meta.graph.min_edge_weight == example.min_edge_weight
        )
    filters = [
        cohort.filters.model_dump(exclude_none=True, exclude_defaults=True)
        for cohort in meta.cohorts
    ]
    for scope in filters:
        for key in ("drug_name", "condition"):
            if key in scope:
                scope[key] = scope[key].casefold()
    expected = [json.dumps(scope, sort_keys=True) for scope in example.scopes]
    observed = [json.dumps(scope, sort_keys=True) for scope in filters]
    assert sorted(observed) == sorted(expected), (example.slug, filters, example.scopes)
    dimension = {
        "01-start-years": "start_year",
        "02-phases": "phase",
        "03-compare-phases": "phase",
        "04-recruiting-countries": "country",
        "05-sponsor-drug-network": None,
    }
    assert meta.dimension == dimension[example.slug]


def read_pointer(record: dict[str, JsonValue], pointer: str) -> JsonValue:
    value: JsonValue = record
    for token in pointer.split("/")[1:]:
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, list):
            value = value[int(key)]
        elif isinstance(value, dict):
            value = value[key]
        else:
            raise ValueError(f"Pointer traverses a scalar at {pointer}")
    return value


async def audit(
    registry: ClinicalTrialsClient,
    response: QueryResponse,
    raw_dir: Path | None,
    slug: str,
) -> tuple[int, int]:
    """Each citation must resolve exactly in the cohort that produced its datum."""
    version = await registry.version()
    meta = response.meta
    assert (version.api_version, version.data_timestamp) == (
        meta.api_version,
        meta.data_timestamp,
    ), (
        "Registry index changed before the audit. Rerun the examples against a single index."
    )
    records = {}
    for cohort in meta.cohorts:
        found = await registry.search(cohort.params)
        assert found.pages == cohort.pages
        assert found.total_count == cohort.registry_total
        assert len(found.records) == cohort.studies_fetched
        lookup = {record_id(raw): raw for raw in found.records}
        assert len(lookup) == cohort.unique_studies
        records[cohort.id] = lookup
        if raw_dir is not None:
            raw_dir.mkdir(parents=True, exist_ok=True)
            (raw_dir / f"{slug}.{cohort.id}.json").write_text(
                json.dumps(found.records, ensure_ascii=False), encoding="utf-8"
            )

    spec = response.visualization
    cited: list[tuple[str, list[Citation]]] = (
        [
            (meta.cohorts[0].id, element.citations)
            for element in [*spec.data.nodes, *spec.data.edges]
        ]
        if isinstance(spec, NetworkGraph)
        else [(row.cohort_id, row.citations) for row in spec.data]
    )
    citations = fields = 0
    for cohort_id, witnesses in cited:
        for citation in witnesses:
            raw = records[cohort_id][citation.nct_id]
            citations += 1
            for field in citation.fields:
                value = read_pointer(raw, field.path)
                assert type(value) is type(field.value) and value == field.value, (
                    citation.nct_id,
                    field.path,
                )
                fields += 1
    assert version == await registry.version(), (
        "Registry index changed during the audit."
    )
    return citations, fields


async def capture(args: argparse.Namespace) -> None:
    commit = (
        args.commit
        or subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
    )
    run = {
        "generated_at": datetime.now(UTC).isoformat(),
        "service_commit": commit,
        "runs": [],
    }
    files: dict[str, bytes] = {}
    async with (
        httpx.AsyncClient(
            base_url=args.base_url, timeout=70, trust_env=False
        ) as client,
        httpx.AsyncClient(timeout=15, trust_env=False) as registry_http,
    ):
        (await client.get("/healthz")).raise_for_status()
        registry = ClinicalTrialsClient(registry_http)
        for example in EXAMPLES:
            request = (json.dumps({"query": example.query}, indent=2) + "\n").encode(
                "utf-8"
            )
            start = perf_counter()
            http = await client.post(
                "/api/v1/query",
                content=request,
                headers={"Content-Type": "application/json"},
            )
            elapsed_ms = round((perf_counter() - start) * 1000)
            if http.status_code != 200:
                raise RuntimeError(
                    f"{example.slug}: HTTP {http.status_code} {http.text[:400]}"
                )
            response = QueryResponse.model_validate_json(http.content)
            check_scope(example, response)
            citations, fields = await audit(
                registry, response, args.raw_dir, example.slug
            )
            request_name = example.slug + ".request.json"
            response_name = example.slug + ".response.json"
            files[request_name] = request
            files[response_name] = http.content
            meta = response.meta
            run["runs"].append(
                {
                    "example": example.slug,
                    "request": request_name,
                    "response": response_name,
                    "response_sha256": hashlib.sha256(http.content).hexdigest(),
                    "response_bytes": len(http.content),
                    "elapsed_ms": elapsed_ms,
                    "http_status": http.status_code,
                    "planner_model": meta.planner_model,
                    "api_version": meta.api_version,
                    "data_timestamp": meta.data_timestamp,
                    "retrieval_finished_at": meta.retrieval_finished_at.isoformat(),
                    "complete": meta.complete,
                    "citation_instances_audited": citations,
                    "field_values_audited": fields,
                    "cohorts": [
                        {
                            "label": c.label,
                            "pages": c.pages,
                            "candidate_studies": c.registry_total,
                            "eligible_studies": c.eligible_studies,
                        }
                        for c in meta.cohorts
                    ],
                }
            )
            print(
                f"{example.slug}: HTTP 200 in {elapsed_ms} ms, {len(http.content)} bytes, "
                f"{citations} citations and {fields} exact values verified",
                flush=True,
            )
    args.output.mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        (args.output / name).write_bytes(value)
    (args.output / "manifest.json").write_text(
        json.dumps(run, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=ROOT / "examples")
    parser.add_argument(
        "--raw-dir", type=Path, help="Optional location for audit replay snapshots."
    )
    parser.add_argument(
        "--commit", help="Service source commit, required when running outside Git."
    )
    asyncio.run(capture(parser.parse_args()))
