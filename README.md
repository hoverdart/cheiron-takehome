# ClinicalTrials.gov Query-to-Visualization

Ask a question about registered studies and get a versioned chart or network specification. OpenAI interprets the question into a validated plan. The service retrieves every registry page for that plan and computes distinct-study counts. Each displayed count carries the contributing NCT IDs and the exact source fields that support it.

## Run locally

Use Python 3.12, [uv](https://docs.astral.sh/uv/), and an OpenAI API key with access to `gpt-4.1-mini` or another model that supports strict Structured Outputs.

```sh
uv sync --project backend --locked --python 3.12
test -e .env || cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env` at the repository root. Set `OPENAI_MODEL` to override the default. If `.env` already exists, edit it in place. Exported variables take precedence.

```sh
uv run --project backend --locked uvicorn app.main:app --app-dir backend --host 127.0.0.1
```

Use the commands below or open the [interactive API docs](http://127.0.0.1:8000/docs).

```sh
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/api/v1/query \
  -H 'Content-Type: application/json' \
  --data '{"query":"Compare trial phases for pembrolizumab and nivolumab studies starting since 2024."}'
```

## API and examples

`POST /api/v1/query` takes a required `query` string and optional `filters` for drug, condition, lead sponsor, country, phases, overall statuses, start years and study type. Compatible structured constraints and natural-language constraints are intersected. An ambiguous or unsupported request returns a typed 422 with an explanation.

The response contains `schema_version`, `visualization`, and `meta`. The visualization specifies the chart or graph type, title, encodings, data and citations. Metadata reports the resolved cohort filters, registry parameters and version, page and study counts, sort order and exclusions. See the [request and response contract](docs/api-contract.md) and [generated OpenAPI schema](docs/openapi.json).

| Live question | Output |
| --- | --- |
| Pembrolizumab study starts by year | [Time series](examples/01-start-years.response.json) |
| Interventional ulcerative colitis studies by phase | [Bar chart](examples/02-phases.response.json) |
| Pembrolizumab versus nivolumab studies by phase | [Grouped bars](examples/03-compare-phases.response.json) |
| Countries with overall-recruiting pancreatic cancer trials | [Geographic ranking](examples/04-recruiting-countries.response.json) |
| Lead sponsors and drugs for interventional melanoma trials | [Network graph](examples/05-sponsor-drug-network.response.json) |

The [manifest](examples/manifest.json) links the exact requests and unmodified HTTP response bodies, along with the model, service commit, registry version, response hashes and citation audit results. The service also supports drug–drug co-occurrence graphs. Requests for same-arm combinations or actual co-administration require a different analysis.

## Design and tradeoffs

- A single model call proposes a strictly structured plan, with at most one repair when validation fails. The service owns all URL parameters, arithmetic and citations.
- ClinicalTrials.gov search establishes candidate membership. The service checks exact recorded drug names and aliases, lead sponsor, phase, country, status and dates where applicable. Per-cohort metadata records the search and local selection rules.
- Tables share a dimension engine and distinct-NCT counting. A study may contribute to multiple phase or geographic buckets and may appear in both comparison cohorts. Overall recruiting status is study-wide. Recruiting-site queries scope eligibility to explicitly recruiting sites.
- Full cursor traversal and before/after version checks precede analytics. A broad request can fail with a scope error. Top-N and graph display limits are applied after eligible records are counted. The response preserves all citations for each displayed number.
- Name normalization handles case, whitespace, and Unicode compatibility forms. Registry indexing and name variants limit recall. Related sponsor organizations and brand/generic variants remain separate graph nodes unless they share the same recorded name.
- The backend covers study metadata counts, including estimated start years unless the question explicitly asks for actual dates. Registry records are updated over time. A stable data timestamp provides a consistency check, with no transactional snapshot guarantee. The service supports study-level analytics and cannot measure treatment effects or individual outcomes.

See [architecture and budgets](docs/architecture.md) and [data semantics](docs/data-semantics.md) for the implementation details. With more time, the next priorities are broader independent planner evaluation, richer intervention identity resolution, and additional numeric visualization types.

## Verify

The smoke checks use explicitly synthetic data and injected boundaries. They run without a registry connection or model key.

```sh
uv sync --project backend --locked --python 3.12
uv run --project backend --locked ruff format --check backend/app scripts
uv run --project backend --locked ruff check backend/app scripts
(cd backend && uv run --locked mypy)
PYTHONPATH=backend uv run --project backend --locked python scripts/check_smoke.py
PYTHONPATH=backend uv run --project backend --locked python scripts/export_contract.py
```

With the service running and network access, regenerate and audit the live examples:

```sh
PYTHONPATH=backend uv run --project backend --locked python scripts/run_examples.py
```

Outside a Git checkout, pass `--commit` with the running service's source revision. The audit replays each registry search on the same index and resolves every cited field. See the [engineering handoff](docs/handoff.md) for executed commands, milestone results and independent validation status.

## AI disclosure

Codex assisted with implementation, documentation, and engineering checks. The application's OpenAI model is constrained to planning. The implementation separates that output from the computation, and validates chart and graph values against exact source fields. The included smoke checks and live citation replay are engineering checks. Claude's independent test suite and validation report remain pending.

## TrialScope explorer

The optional web interface starts with a labeled recorded example and can run questions against the backend. It shows the registry scope beside each chart, and its Data view offers keyboard access to the same exact source records.

Use Node 24. With the API running on port 8000, start the explorer in a second terminal.

```sh
cd frontend
npm ci
npm run dev
```

Open [TrialScope](http://127.0.0.1:5173/). To point Vite at a different local API, start it with `TRIALS_API_URL=http://127.0.0.1:8767 npm run dev`. Recorded examples work with Vite alone. Live requests go through the backend proxy and use server-side credentials.

```sh
npm run generate
npm run lint
npm run typecheck
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

With a credentialed backend, set `TRIALS_LIVE=1` to include the live browser test. Set `PLAYWRIGHT_CHANNEL=chrome` to use an installed Chrome. See the [design brief](docs/DESIGN.md) and [frontend handoff](docs/frontend-handoff.md).
