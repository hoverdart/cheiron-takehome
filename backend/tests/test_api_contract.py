"""HTTP contract: schemas, status mapping, error envelope, deadlines, admission, cancellation."""

import asyncio
import json
import re

import httpx
import pytest
from conftest import (
    REPO,
    FakeRegistry,
    ScriptedPlanner,
    error_code,
    load_synthetic,
    ok,
    post,
)
from fastapi.testclient import TestClient

import app.main as main_module
from app.errors import ServiceError
from app.main import create_app
from app.schemas.plan import Plan
from app.schemas.response import QueryResponse

PHASE = {
    "operation": "aggregate",
    "dimension": "phase",
    "filters": {"condition": "Synthetic Condition"},
}


def golden_registry(**kwargs):
    return FakeRegistry(load_synthetic("golden_three.json"), **kwargs)


# ---------------------------------------------------------------- schema artifacts


def test_committed_openapi_matches_running_app():
    committed = json.loads((REPO / "docs" / "openapi.json").read_text())
    assert (
        create_app(planner=ScriptedPlanner(PHASE), registry=FakeRegistry()).openapi() == committed
    )


def test_committed_plan_schema_matches_model():
    committed = json.loads((REPO / "docs" / "plan.schema.json").read_text())
    assert Plan.model_json_schema() == committed


def test_healthz_needs_no_boundaries():
    planner, registry = ScriptedPlanner(PHASE), FakeRegistry()
    with TestClient(create_app(planner=planner, registry=registry)) as client:
        response = client.get("/healthz")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})
    assert planner.calls == [] and registry.version_calls == 0


@pytest.mark.parametrize(
    ("plan", "kind"),
    [
        (PHASE, "bar_chart"),
        ({**PHASE, "dimension": "start_year"}, "time_series"),
        (
            {"operation": "network", "network": "drug_drug", "filters": PHASE["filters"]},
            "network_graph",
        ),
        (
            {"operation": "network", "network": "sponsor_drug", "filters": PHASE["filters"]},
            "network_graph",
        ),
        (
            {
                "operation": "compare",
                "dimension": "phase",
                "cohorts": [
                    {"label": "One", "filters": {"sponsor": "Sponsor One"}},
                    {"label": "Two", "filters": {"sponsor": "Sponsor Two"}},
                ],
            },
            "grouped_bar_chart",
        ),
        (
            {
                "operation": "compare",
                "dimension": "start_year",
                "cohorts": [
                    {"label": "One", "filters": {"sponsor": "Sponsor One"}},
                    {"label": "Two", "filters": {"sponsor": "Sponsor Two"}},
                ],
            },
            "time_series",
        ),
    ],
)
def test_each_chart_type_validates_and_carries_metadata(plan, kind):
    planner = ScriptedPlanner(plan)
    body = ok(post(planner, golden_registry()))
    QueryResponse.model_validate(body)
    assert body["visualization"]["type"] == kind
    assert body["visualization"]["title"].strip()
    meta = body["meta"]
    assert meta["planner_model"] == planner.model
    assert meta["endpoint"] == "https://clinicaltrials.gov/api/v2/studies"
    assert meta["retrieval_started_at"] <= meta["retrieval_finished_at"]
    assert meta["interpretation"] and meta["counting_rule"]
    for cohort in meta["cohorts"]:
        assert "pageToken" not in cohort["params"], "cursor values are omitted"
    if kind != "network_graph":
        rows = body["visualization"]["data"]
        keys = [r["category_key"] for r in rows]
        # category_order lists each displayed category once, in display order.
        assert meta["category_order"] == list(dict.fromkeys(keys))
        if plan["operation"] == "compare":
            assert body["visualization"]["encoding"]["series"] is not None
            assert len({r["cohort_id"] for r in rows}) == 2


# ---------------------------------------------------------------- error mapping


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ServiceError(502, "REGISTRY_ERROR", "upstream"), 502),
        (ServiceError(502, "REGISTRY_CHANGED", "changed"), 502),
        (ServiceError(504, "TIMEOUT", "slow"), 504),
        (ServiceError(422, "SCOPE_LIMIT", "broad", "narrow it"), 422),
    ],
)
def test_registry_service_errors_keep_status_and_code(error, status):
    response = post(ScriptedPlanner(PHASE), golden_registry(search_error=error))
    assert response.status_code == status
    assert error_code(response) == error.code


def test_unexpected_registry_exception_is_opaque():
    response = post(ScriptedPlanner(PHASE), golden_registry(search_error=KeyError("/etc/passwd")))
    assert (response.status_code, error_code(response)) == (500, "INTERNAL_ERROR")
    assert "passwd" not in response.text and "KeyError" not in response.text


def test_version_failure_is_reported():
    registry = golden_registry(versions=[ServiceError(502, "REGISTRY_ERROR", "down")])
    response = post(ScriptedPlanner(PHASE), registry)
    assert (response.status_code, error_code(response)) == (502, "REGISTRY_ERROR")
    assert registry.searches == []


def test_index_change_between_checks_is_registry_changed():
    from conftest import VERSION

    from app.interfaces import RegistryVersion

    later = RegistryVersion(VERSION.api_version, "2026-01-02T00:00:00")
    response = post(ScriptedPlanner(PHASE), golden_registry(versions=[VERSION, later]))
    assert (response.status_code, error_code(response)) == (502, "REGISTRY_CHANGED")


def test_request_ids_are_unique_and_opaque():
    responses = [
        post(ScriptedPlanner({"operation": "clarify", "clarification": "?"}), FakeRegistry())
        for _ in range(3)
    ]
    request_ids = [r.json()["error"]["request_id"] for r in responses]
    assert len(set(request_ids)) == 3
    assert all(re.fullmatch(r"[0-9a-f]{32}", rid) for rid in request_ids)


# ---------------------------------------------------------------- deadlines and admission


def test_deadline_returns_504_and_cancels_planner(monkeypatch):
    monkeypatch.setattr(main_module, "QUERY_DEADLINE", 0.05)
    cancelled = []

    async def slow(**_):
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    response = post(ScriptedPlanner(slow), FakeRegistry())
    assert (response.status_code, error_code(response)) == (504, "TIMEOUT")
    assert cancelled == [True]


def test_admission_limit_returns_busy_and_recovers():
    gate = asyncio.Event()
    entered = []

    async def blocked(**_):
        entered.append(True)
        await gate.wait()
        return PHASE

    async def scenario():
        registry = golden_registry()
        app = create_app(planner=ScriptedPlanner(blocked), registry=registry)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            body = {"query": "Synthetic question"}
            first = [
                asyncio.create_task(client.post("/api/v1/query", json=body))
                for _ in range(main_module.MAX_INFLIGHT)
            ]
            while len(entered) < main_module.MAX_INFLIGHT:
                await asyncio.sleep(0.01)
            overflow = await client.post("/api/v1/query", json=body)
            health = await client.get("/healthz")
            gate.set()
            done = await asyncio.gather(*first)
            after = await client.post("/api/v1/query", json=body)
        return overflow, health, done, after

    overflow, health, done, after = asyncio.run(scenario())
    assert (overflow.status_code, error_code(overflow)) == (503, "BUSY")
    assert health.status_code == 200, "liveness must not queue behind queries"
    assert [r.status_code for r in done] == [200] * main_module.MAX_INFLIGHT
    assert after.status_code == 200


def test_client_disconnect_cancels_in_flight_work():
    started, cancelled = asyncio.Event(), []

    async def forever(**_):
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    async def scenario():
        app = create_app(planner=ScriptedPlanner(forever), registry=FakeRegistry())
        body = json.dumps({"query": "Synthetic question"}).encode()
        sent: list[dict] = []
        delivered = False

        async def receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            await started.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/query",
            "raw_path": b"/api/v1/query",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"content-type", b"application/json")],
            "client": ("test", 1),
            "server": ("test", 80),
        }
        await asyncio.wait_for(app(scope, receive, send), timeout=5)
        return sent

    sent = asyncio.run(scenario())
    assert cancelled == [True]
    statuses = [m["status"] for m in sent if m["type"] == "http.response.start"]
    assert statuses in ([], [204])


# ---------------------------------------------------------------- response safety


def test_error_bodies_never_leak_internals():
    secrets = 'sk-proj-SECRET OPENAI_API_KEY Traceback File "/Users'
    planner = ScriptedPlanner(RuntimeError(secrets))
    response = post(planner, FakeRegistry())
    for fragment in ("sk-proj", "OPENAI_API_KEY", "Traceback", "/Users"):
        assert fragment not in response.text


def test_response_byte_budget_is_a_scope_error(monkeypatch):
    monkeypatch.setattr(main_module, "MAX_RESPONSE_BYTES", 500)
    response = post(ScriptedPlanner(PHASE), golden_registry())
    assert (response.status_code, error_code(response)) == (422, "SCOPE_LIMIT")
