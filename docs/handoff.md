# Engineering handoff

## Contract freeze · November 27, 2026

The commit introducing this file freezes public schema 1.0 and plan schema 1. The change includes `backend/app/schemas`, the injectable interfaces, FastAPI liveness and schema routes, the generated schemas and two raw registry page probes. Start independent backend tests from [API contract](api-contract.md) and [data semantics](data-semantics.md). UI consumers can use the public OpenAPI artifact.

- `uv sync --project backend --python 3.12` installed 27 locked packages.
- `uv run --project backend --no-sync ruff check backend/app scripts` and `cd backend && uv run --no-sync mypy` passed.
- Four in-process checks passed for liveness, OpenAPI, invalid input and the scaffold's explicitly unavailable query path. External-boundary checks used ClinicalTrials.gov v2 directly. No live model or completed backend execution was tested in this milestone.
- Next stage implements the compiler, cursor traversal, normalized records, analytics and provider without changes to the wire shapes.

## Registry retrieval and normalization · November 27, 2026

The commit for this milestone adds `backend/app/registry.py` and `backend/app/studies.py`. The v1 schemas and injection interfaces are unchanged. The compiler builds the verified projection, quotes validated terms, and supplies typed whole-year and study-type constraints. The client checks cursor progression, unique totals, conflicting duplicates, byte budgets and bounded retries. Normalization preserves registry values at exact JSON Pointers.

- Ruff and mypy passed. An offline HTTP transport smoke replayed the two captured pages with a four-record terminal envelope and rejected a repeated cursor.
- The production client retrieved all **7 records over 4 pages** for a quoted Pancreatic Cancer search with status RECRUITING and start years 1990–2005. The registry version matched before and after traversal.
- OpenAI model metadata returned HTTP 200 for `gpt-4.1-mini`. The dated snapshot alias returned HTTP 404. No structured completion was attempted in this milestone.
- Next stage adds deterministic tables, graphs and citation limits. Independent tests are still pending.

## Analytics and provenance · November 27, 2026

The analytics commit adds a shared dimension registry, tabular aggregation, two network variants, and bounded citation materialization. It keeps the frozen v1 HTTP and planner shapes. Chart rows align across comparison cohorts. The graph keeps the full-cohort weight for displayed nodes, reports exclusions, and retains complete evidence for every displayed relationship.

- Ruff and mypy passed.
- Seven in-process smoke cases matched manually calculated outputs for phase overlap, explicit-year zero fill, both site recruitment modes, cohort comparison, and both network variants.
- Every tabular citation pointer in those cases resolved to its exact input value. The cases used synthetic records and did not verify the live query endpoint.
- Next stage connects structured planning, query orchestration and request budgets. Independent tests remain pending.

## End-to-end query service · November 27, 2026

This milestone connects the OpenAI Structured Outputs planner, semantic filter intersection, the registry and analytics through `POST /api/v1/query`. It adds cancellation, body and result limits, bounded query concurrency and typed failures. The generated HTTP and planner schemas were regenerated and matched the frozen artifacts.

- `uv run --project backend --no-sync ruff check backend/app scripts` and `cd backend && uv run --no-sync mypy` passed.
- `PYTHONPATH=backend uv run --project backend --no-sync python scripts/check_smoke.py` passed eight synthetic chart/repair cases, six error cases and liveness. It verifies pointer values for tables and graphs and exercises duplicate IDs, overlap, both recruitment modes, date precision and year zero fill.
- Uvicorn returned HTTP 200 for a live natural-language pancreatic cancer phase distribution. It used `gpt-4.1-mini`, a complete 265-record candidate set over three pages, and produced a 173,034-byte citation-bearing response.
- Next stage captures the five audited live outputs, completes documentation and verifies clean packaging. Independent tests and the validation report remain with Claude.

## Registry pacing adjustment · November 27, 2026

The first example attempt received repeated upstream HTTP 429 responses late in the 100-record cursor chain. The API returned a typed failure without a chart. A direct 500-record projection probe returned HTTP 200, 1,297,490 bytes and a continuation cursor. The production default now uses 500-record pages, shares a 500 ms request interval across a process, and applies a shared backoff when the registry rate-limits. This changes no schema or completeness rule.

Ruff, mypy and the endpoint smoke script passed. Six additional in-process HTTP transport checks passed for 429 recovery, 503 recovery, no retry after 400, disagreement with the initial total, the unique-study cap and the page cap.

## Recorded date interpretation · November 27, 2026

The first post-pacing live trend returned HTTP 200. The scope audit rejected it because the planner inferred actual dates and an upper bound from the word “started.” The planner instructions now explicitly interpret generic start-date language as recorded dates, preserve open-ended years and leave study type unset unless the request specifies it. The trend example spells out the estimate convention. The audit retains strict expected scope checks.

Ruff, mypy and the synthetic smoke checks passed. A real planner-only check returned the expected operation, dimension, date mode and cohort scopes for the original trend wording and all five capture prompts. Live service capture and citation replay are the next gate.

## Live examples and candidate handoff · November 27, 2026

The manifest and five JSON pairs were captured against service commit `07e500d` using `gpt-4.1-mini` and registry v2.0.5 at index timestamp `2026-11-27T10:00:05`.

- `PYTHONPATH=backend uv run --project backend --no-sync python scripts/run_examples.py --base-url http://127.0.0.1:8766 --raw-dir /tmp/cheiron-example-raw` returned five HTTP 200 responses. Replaying all six cohort searches verified **2,192 citation instances** and **10,450 exact field values**. The start-year example consumed three pages and the comparison consumed two and one. The manifest includes request/response links, byte sizes, hashes, candidate and eligible totals, and page counts.
- A separate live drug–drug request for 2025 interventional melanoma studies returned 39 nodes and 64 edges. Registry replay verified 117 citation instances and 838 exact values. A same-arm administration request returned HTTP 422 `AMBIGUOUS_QUERY`.
- An additional injected-boundary check passed for the concurrent query cap, cancellation of in-flight work, liveness under load, empty successful responses and recovery of admission slots.
- Claude's independent tests and report were absent from this checkout. The engineering smoke suite, known planner corrections and live audits are recorded here. Independent review and candidate review remain open.

## Clean checkout gate · November 27, 2026

A local `git clone --no-local` of `826b7c2` installed the locked backend with Python 3.12.13. The README formatting, lint, type, smoke and schema export commands all passed. Both regenerated schemas matched the committed artifacts. All five example pairs passed schema and completeness checks, and response byte lengths and SHA-256 hashes matched the manifest. The checkout stayed clean. `pytest -q` exited 5 with no tests collected because the independent suite was absent. The independently owned test gate remains open.
