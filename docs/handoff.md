# Engineering handoff

## Contract freeze · November 27, 2026

The commit introducing this file freezes public schema 1.0 and plan schema 1. The change includes `backend/app/schemas`, the injectable interfaces, FastAPI liveness and schema routes, the generated schemas and two raw registry page probes. Start independent backend tests from [API contract](api-contract.md) and [data semantics](data-semantics.md). UI consumers can use the public OpenAPI artifact.

- `uv sync --project backend --python 3.12` installed 27 locked packages.
- `uv run --project backend --no-sync ruff check backend/app scripts` and `cd backend && uv run --no-sync mypy` passed.
- Four in-process checks passed for liveness, OpenAPI, invalid input and the scaffold's explicitly unavailable query path. External-boundary checks used ClinicalTrials.gov v2 directly. No live model or completed backend execution was tested in this milestone.
- Next stage implements the compiler, cursor traversal, normalized records, analytics and provider without changes to the wire shapes.
