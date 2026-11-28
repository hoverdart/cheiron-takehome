"""Planner evaluation harness for the hand-labeled held-out set in planner_gold.json.

Scores the *resolved* plan produced by the production planning path (planner call, schema
validation, one repair, semantic validation and filter intersection) against gold labels.
Offline tests drive it with scripted planners; the opt-in live run uses the configured model.

CLI (calls the real model; costs tokens):
    cd backend && RUN_LIVE_PLANNER=1 PYTHONPATH=. uv run python tests/evals/planner_eval.py \
        --out tests/evals/results/planner-eval.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import unicodedata
from collections import Counter
from datetime import UTC, datetime
from itertools import permutations
from pathlib import Path
from typing import Any

from app.errors import ServiceError
from app.interfaces import Planner
from app.planning import ResolvedPlan, make_plan
from app.schemas.request import QueryRequest

GOLD = Path(__file__).with_name("planner_gold.json")
FILTER_KEYS = (
    "drug_name",
    "condition",
    "sponsor",
    "country",
    "phases",
    "statuses",
    "start_year",
    "end_year",
    "study_type",
)
PLAN_FIELDS = (
    "operation",
    "dimension",
    "network",
    "location_mode",
    "date_mode",
    "sort",
    "limit",
    "min_edge_weight",
)


def load_gold() -> dict[str, Any]:
    return json.loads(GOLD.read_text())


def _text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def _value_matches(expected: Any, actual: Any) -> bool:
    if isinstance(expected, dict):
        if "any_of" in expected:
            return any(_value_matches(option, actual) for option in expected["any_of"])
        if "not_contains" in expected:
            values = set(actual or [])
            nonempty = not expected.get("nonempty") or bool(values)
            return nonempty and not values & set(expected["not_contains"])
        raise ValueError(f"unknown matcher {expected}")
    if isinstance(expected, list):
        return isinstance(actual, list) and set(expected) == set(actual)
    if isinstance(expected, str):
        return isinstance(actual, str) and _text(expected) == _text(actual)
    return expected == actual


def filter_mismatches(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    """Absent expected keys must be unset; an inferred extra filter narrows scope wrongly."""
    wrong = []
    for key in FILTER_KEYS:
        if key in expected:
            if not _value_matches(expected[key], actual.get(key)):
                wrong.append(f"filters.{key}={actual.get(key)!r}")
        elif actual.get(key) not in (None, []):
            wrong.append(f"filters.{key}={actual.get(key)!r} (unrequested)")
    return wrong


def describe(resolved: ResolvedPlan) -> dict[str, Any]:
    plan = resolved.plan
    return {
        "outcome": "plan",
        "operation": plan.operation,
        "dimension": plan.dimension,
        "network": plan.network,
        "location_mode": plan.location_mode,
        "date_mode": plan.date_mode,
        "sort": resolved.sort,
        "limit": plan.limit,
        "min_edge_weight": plan.min_edge_weight,
        "cohorts": [cohort.filters.model_dump(mode="json") for cohort in resolved.cohorts],
    }


def mismatches(expect: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    if expect["outcome"] != actual["outcome"]:
        return [f"outcome={actual['outcome']}"]
    if expect["outcome"] != "plan":
        return []
    wrong = [
        f"{field}={actual[field]!r}"
        for field in PLAN_FIELDS
        if field in expect and not _value_matches(expect[field], actual[field])
    ]
    for field, default in (("location_mode", "any_site"), ("date_mode", "recorded")):
        if field not in expect and actual[field] != default:
            wrong.append(f"{field}={actual[field]!r} (unrequested)")
    if "network" not in expect and actual["network"] is not None:
        wrong.append(f"network={actual['network']!r}")
    if "cohorts" in expect:
        if len(expect["cohorts"]) != len(actual["cohorts"]):
            return [*wrong, f"cohorts={len(actual['cohorts'])}"]
        best = min(
            (
                [
                    m
                    for e, a in zip(expect["cohorts"], order, strict=True)
                    for m in filter_mismatches(e, a)
                ]
                for order in permutations(actual["cohorts"])
            ),
            key=len,
        )
        wrong.extend(f"cohort.{m}" for m in best)
    else:
        if len(actual["cohorts"]) != 1:
            return [*wrong, f"cohorts={len(actual['cohorts'])}"]
        wrong.extend(filter_mismatches(expect.get("filters", {}), actual["cohorts"][0]))
    return wrong


def score(case: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
    options = [case["expect"], *case.get("alternatives", [])]
    attempts = [mismatches(option, actual) for option in options]
    passed = any(not attempt for attempt in attempts)
    return {
        "id": case["id"],
        "class": case["class"],
        "query": case["query"],
        "passed": passed,
        "outcome_correct": actual["outcome"] in {o["outcome"] for o in options},
        "mismatches": [] if passed else attempts[0],
        "actual": actual,
    }


async def run_case(planner: Planner, case: dict[str, Any], reference_year: int) -> dict[str, Any]:
    request = QueryRequest.model_validate(
        {"query": case["query"], "filters": case.get("filters", {})}
    )
    try:
        actual = describe(await make_plan(request, planner, reference_year))
    except ServiceError as error:
        actual = {"outcome": error.code, "message": error.message}
    return score(case, actual)


async def evaluate(
    planner: Planner, cases: list[dict[str, Any]], reference_year: int
) -> list[dict[str, Any]]:
    return [await run_case(planner, case, reference_year) for case in cases]


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    by_class: dict[str, list[int]] = {}
    for result in results:
        tally = by_class.setdefault(result["class"], [0, 0])
        tally[0] += result["passed"]
        tally[1] += 1
    failure_fields = Counter(m.split("=")[0] for r in results for m in r["mismatches"])
    return {
        "passed": sum(r["passed"] for r in results),
        "total": len(results),
        "outcome_correct": sum(r["outcome_correct"] for r in results),
        "by_class": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_class.items())},
        "failure_fields": dict(failure_fields.most_common()),
    }


async def _live(out: Path) -> dict[str, Any]:
    import httpx
    from dotenv import load_dotenv

    from app.provider import MODEL, OpenAIPlanner

    load_dotenv(Path(__file__).resolve().parents[3] / ".env", interpolate=False)
    gold = load_gold()
    model = os.getenv("OPENAI_MODEL", MODEL)
    started = datetime.now(UTC)
    async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5), trust_env=False) as http:
        planner = OpenAIPlanner(http, os.getenv("OPENAI_API_KEY"), model)
        results = await evaluate(planner, gold["cases"], gold["reference_year"])
    report = {
        "model": model,
        "reference_year": gold["reference_year"],
        "started_at": started.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "summary": summarize(results),
        "results": results,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if os.getenv("RUN_LIVE_PLANNER") != "1":
        sys.exit("Set RUN_LIVE_PLANNER=1 to confirm a paid model evaluation.")
    summary = asyncio.run(_live(args.out))["summary"]
    print(json.dumps(summary, indent=2))
