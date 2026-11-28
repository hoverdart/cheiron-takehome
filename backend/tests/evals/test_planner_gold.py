"""Offline checks of the gold labels and the scoring harness, plus the opt-in live run.

The offline part needs no model. It proves each gold plan is expressible in the plan schema
and survives production validation, and that the scorer detects wrong answers.
"""

import asyncio
import os
from typing import Any

import planner_eval
import pytest

from app.schemas.plan import Plan
from app.schemas.request import QueryRequest

GOLD = planner_eval.load_gold()
CASES = GOLD["cases"]


def first_choice(value: Any) -> Any:
    if isinstance(value, dict) and "any_of" in value:
        return first_choice(value["any_of"][0])
    if isinstance(value, dict) and "not_contains" in value:
        return ["RECRUITING", "ACTIVE_NOT_RECRUITING"]
    return value


def realize(expect: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """Build a plan candidate a perfect planner could return for this label."""
    if expect["outcome"] == "AMBIGUOUS_QUERY":
        return {"operation": "clarify", "clarification": "Which one?"}
    if expect["outcome"] == "UNSUPPORTED_QUERY":
        return {"operation": "unsupported", "clarification": "Try a count."}
    plan: dict[str, Any] = {
        k: first_choice(expect[k]) for k in planner_eval.PLAN_FIELDS if k in expect and k != "sort"
    }
    if expect.get("sort"):
        plan["sort"] = expect["sort"]
    if "cohorts" in expect:
        plan["cohorts"] = [
            {"label": f"Cohort {i}", "filters": {k: first_choice(v) for k, v in c.items()}}
            for i, c in enumerate(expect["cohorts"])
        ]
    else:
        plan["filters"] = {k: first_choice(v) for k, v in expect.get("filters", {}).items()}
    return plan


class LabelPlanner:
    model = "gold-label-planner"

    def __init__(self, candidate: dict[str, Any]) -> None:
        self.candidate = candidate

    async def propose(self, request, *, reference_year, repair=None):
        return self.candidate


def test_gold_set_size_and_unique_ids():
    assert 30 <= len(CASES) <= 40
    assert len({c["id"] for c in CASES}) == len(CASES)
    assert GOLD["_provenance"].startswith("Hand-labeled")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_gold_request_is_valid(case):
    QueryRequest.model_validate({"query": case["query"], "filters": case.get("filters", {})})


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_label_is_realizable_and_scores_as_pass(case):
    """A planner returning exactly the label passes through production validation and scoring.

    Combination-guard cases (adv-01) are labeled AMBIGUOUS: realizing that label returns
    clarify. Separately, test_guard_overrides_cooccurrence_candidate proves the guard holds
    even when the model returns a co-occurrence network.
    """
    candidate = realize(case["expect"], case)
    if candidate.get("operation") not in {"clarify", "unsupported"}:
        Plan.model_validate(candidate)
    result = asyncio.run(
        planner_eval.run_case(LabelPlanner(candidate), case, GOLD["reference_year"])
    )
    assert result["passed"], result


def test_guard_overrides_cooccurrence_candidate():
    case = next(c for c in CASES if c["id"] == "adv-01")
    candidate = {
        "operation": "network",
        "network": "drug_drug",
        "filters": {"condition": "breast cancer"},
    }
    result = asyncio.run(
        planner_eval.run_case(LabelPlanner(candidate), case, GOLD["reference_year"])
    )
    assert result["passed"] and result["actual"]["outcome"] == "AMBIGUOUS_QUERY"


def test_scorer_rejects_wrong_answers():
    """Negative control: always answering 'phase for asthma' must fail most cases."""
    wrong = LabelPlanner(
        {"operation": "aggregate", "dimension": "phase", "filters": {"condition": "asthma"}}
    )
    results = asyncio.run(planner_eval.evaluate(wrong, CASES, GOLD["reference_year"]))
    summary = planner_eval.summarize(results)
    assert summary["passed"] <= 2, summary  # only dist-like 'phase for asthma' labels may pass
    assert any(not r["outcome_correct"] for r in results)


def test_scorer_flags_unrequested_scope():
    case = next(c for c in CASES if c["id"] == "trend-02")
    candidate = realize(case["expect"], case)
    candidate["filters"]["study_type"] = "INTERVENTIONAL"
    result = asyncio.run(
        planner_eval.run_case(LabelPlanner(candidate), case, GOLD["reference_year"])
    )
    assert not result["passed"]
    assert any("study_type" in m for m in result["mismatches"])


@pytest.mark.live_llm
@pytest.mark.skipif(
    os.getenv("RUN_LIVE_PLANNER") != "1", reason="set RUN_LIVE_PLANNER=1 (paid model calls)"
)
def test_live_planner_evaluation(tmp_path):
    """Measurement, not a gate: writes the per-case report and fails only if the run breaks."""
    report = asyncio.run(planner_eval._live(tmp_path / "planner-eval.json"))
    assert report["summary"]["total"] == len(CASES)
    print(report["summary"])
