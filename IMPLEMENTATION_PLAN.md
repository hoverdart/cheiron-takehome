# ClinicalTrials.gov Query-to-Visualization Agent
## Implementation blueprint | Codex + Claude + Impeccable

**Status:** proposed design, not implemented. **Budget:** approximately 24 hours, including testing and packaging. **Authority:** `ASSIGNMENT.md` (transcribed from the six supplied photos). Where this plan conflicts with the assignment, the assignment wins. All technical choices below are recommendations, not additional evaluator requirements. Do not submit example counts from the assignment as real results.

## 1. Objective and definition of success

Build an AI-enabled, auditable analytics backend that translates an arbitrary supported natural-language clinical-trial question into a typed plan, retrieves matching records from ClinicalTrials.gov, computes results deterministically, and returns a self-contained visualization specification. A compact, responsive web interface should render that contract, provide access to the contributing trials, and make limitations visible.

**Core invariant:** the LLM chooses what computation to request; it never produces data values, source excerpts, raw API expressions, executable code, or clinical conclusions. A chart's numeric values must be reproducible from its contributing study records and documented counting rules. Unsupported questions should receive a useful clarification or error rather than a fabricated visualization.

### Rubric-to-evidence map

| Rubric | Implementation evidence |
|---|---|
| System design (35%) | Stable domain model, composable plan, narrow interfaces, paginated API adapter, robust failures, documented design tradeoffs |
| AI/agent design (20%) | Structured constrained planner; semantic validation; clarification on ambiguity; compiler allowlist; deterministic execution; independent evaluation |
| Code quality (20%) | Typed interfaces, tests across layers, readable modules, focused comments/docstrings, lint/type checks, reproducible setup |
| Coverage (15%) | Trends, distributions, comparisons, geography, sponsor/drug and drug/drug networks; scatter/histogram if core complete |
| Input/output (10%) | Versioned schemas and OpenAPI; encoding and typed data; explicit metadata, examples, predictable errors |
| Bonus | Every datum, including graph nodes and edges, linked to exact source field values and NCT IDs; optional click-to-inspect UI |

### Scope boundaries

- P0: backend, all five appendix question classes, five real JSON examples, full provenance, README, deterministic tests.
- P1: histogram and scatter, live smoke tests, small beautiful demo UI with evidence drawer, browser tests, polish.
- P2: deployment, map visualization, persistent result cache, export, synonym/ontology enrichment. Do not sacrifice P0 to build P2.
- No patient-level inference, efficacy or treatment recommendations, private data, autonomous web browsing, arbitrary SQL, vector store, multi-agent runtime, or full corpus ingestion. Registry study counts are not medical outcomes.
- Time-series, bar and grouped bar, networks and single-value queries (one-bar spec) are sufficient first; unsupported analytics should be explicit.

## 2. Architecture and technology choices

Recommended stack: Python 3.12, FastAPI, Pydantic v2, httpx, pytest, Ruff, mypy (or pyright), a single configurable LLM adapter with JSON Schema structured output where supported. Frontend: React + TypeScript + Vite, Apache ECharts (bars, lines, scatter, histogram via precomputed bars, graph) and CSS design tokens. Vitest + Testing Library; Playwright for end-to-end. Use lockfiles. Do not add LangChain, a vector database, Redis, Docker orchestration, or a second LLM provider unless it solves a demonstrated issue. Optional Dockerfile/Compose only after local setup works.

```mermaid
flowchart TD
    U[Query + optional filters] --> A[FastAPI request validation]
    A --> P[Planner: constrained LLM]
    P --> V[Semantic validator + filter merge]
    V -->|ambiguous| C[Clarification response]
    V -->|valid| Q[Allowlisted API compiler]
    Q --> F[ClinicalTrials.gov client: pagination + retry]
    F --> N[Normalize and preserve raw field evidence]
    N --> X[Deterministic analytics executor]
    X --> E[Provenance and invariant checks]
    E --> S[Typed visualization + metadata]
    S --> R[React renderer / citation drawer]
```

**Runtime agent model:** a bounded plan/validate/execute workflow, not an autonomous tool loop. The only permitted tool-like operation is the typed retrieval/execution path. The planner receives the supported field catalog, operations, counting rules, and user request. It does not receive arbitrary registry text; treat API content as data, never instructions. One repair attempt on syntactically/semantically invalid plans; after that, return a structured error. No retry loop for unsupported questions. LLM outage: clear 503; optional deterministic fallback only for explicitly documented unambiguous queries (do not silently replace intent). Allow injecting a fake planner in tests and optionally a documented explicit-plan development mode, not a hidden path pretending to be AI.

### Repository layout

```text
clinical-trial-explorer/
├── ASSIGNMENT.md
├── IMPLEMENTATION_PLAN.md
├── AGENTS.md                  # short shared contract, see companion file
├── README.md
├── .env.example              # never include secrets
├── .gitignore
├── Makefile                   # setup, dev, lint, test, examples, package
├── backend/
│   ├── pyproject.toml
│   ├── <dependency lockfile>
│   ├── app/
│   │   ├── main.py            # FastAPI assembly, lifespan, exception handlers
│   │   ├── config.py          # typed settings and budgets
│   │   ├── api/
│   │   │   ├── routes.py      # thin endpoints and DI
│   │   │   └── errors.py
│   │   ├── schemas/
│   │   │   ├── request.py
│   │   │   ├── plan.py
│   │   │   ├── visualization.py
│   │   │   └── evidence.py
│   │   ├── agent/
│   │   │   ├── planner.py     # planner protocol + provider implementation
│   │   │   ├── prompt.py      # schema-grounded, versioned planner instructions
│   │   │   ├── catalog.py     # allowed dimensions, metrics and semantics
│   │   │   └── validator.py   # semantic rules + merge logic
│   │   ├── clinicaltrials/
│   │   │   ├── client.py      # one shared async client, retries, cursor loop
│   │   │   ├── compiler.py    # validated plan -> safe query params
│   │   │   ├── models.py      # normalized study model
│   │   │   └── normalize.py   # source paths, nulls, dates, names
│   │   ├── analytics/
│   │   │   ├── executor.py    # operation dispatch + cohort assembly
│   │   │   ├── dimensions.py  # reusable extractors (single/multi-valued)
│   │   │   ├── aggregate.py   # grouping, counting, comparison, sorting
│   │   │   ├── network.py     # typed nodes, edges, contributing IDs
│   │   │   ├── numeric.py     # optional histogram/scatter
│   │   │   └── provenance.py  # deduplication, evidence + invariants
│   │   ├── visualization/
│   │   │   └── builder.py     # plan/result -> validated output contract
│   │   └── services/
│   │       └── query.py       # orchestration; no HTTP or rendering details
│   └── tests/
│       ├── fixtures/          # synthetic corner cases + dated public snapshots
│       ├── unit/
│       ├── integration/
│       ├── contract/
│       ├── evals/             # gold plans + independently derived results
│       └── live/              # opt-in; never required for offline CI
├── frontend/
│   ├── package.json
│   ├── <dependency lockfile>
│   ├── src/
│   │   ├── app/               # app shell and exploration page
│   │   ├── api/               # typed client and generated contract types
│   │   ├── features/explore/  # query form, filter state, results controller
│   │   ├── components/
│   │   │   ├── ui/            # reusable button, input, dialog, skeleton
│   │   │   ├── charts/        # adapter registry, individual chart components
│   │   │   └── evidence/      # evidence drawer, study list, record links
│   │   ├── styles/            # design tokens + base styles
│   │   └── tests/
│   └── e2e/
├── docs/
│   ├── architecture.md
│   ├── api-contract.md
│   ├── data-semantics.md
│   ├── validation-report.md
│   └── DESIGN.md
├── examples/                 # 3–5 actual request/response pairs + manifest
├── scripts/                  # run_examples.py, package script
└── .github/workflows/ci.yml
```

Create only modules with a real responsibility. Collapse tiny files if that improves readability; do not create empty scaffolding or abstractions solely to match the tree. Backend and frontend never share analytical logic; the frontend only interprets encoding and displays data. Export generated OpenAPI and optionally generate TypeScript types from it to prevent schema drift.

## 3. Request, planner, and response contracts

### Public API

- `POST /api/v1/query`: natural language -> validated visualization response. Synchronous request for MVP; server-enforced deadline and client cancel support. No streaming needed.
- `GET /healthz`: liveness, no paid model calls or remote dependency checks. Optional separate readiness endpoint if useful.
- `GET /docs` and `/openapi.json`: FastAPI generated API documentation. Serve frontend via dev proxy or explicitly configured allowed origins.
- Optional `GET /api/v1/evidence/{result_id}/{datum_id}` ONLY if evidence size forces pagination; inline evidence is preferred for portability. If implemented, preserve all evidence for each result, stable IDs and expiry, and document 404/410 behavior. Do not make correctness depend on a volatile cache.

Proposed request (illustrative):

```json
{
  "query": "How many trials involving pembrolizumab started each year since 2015?",
  "filters": {
    "drug_name": "Pembrolizumab",
    "condition": null,
    "phases": [],
    "statuses": [],
    "country": null,
    "sponsor": null,
    "start_year": 2015,
    "end_year": null,
    "study_type": null
  }
}
```

Require trimmed `query` length 1–2000 (configurable). String filters max 200, no control chars. Dates are integer years with sensible documented bounds and start <= end. Enumerations validated against the field catalog; reject unknown keys with Pydantic `extra=forbid`. Optional filters are omitted/null/empty when unused. Treat filters as constraints, not overrides: identical or compatible values merge (intersection); explicit contradictory natural-language versus structured filters -> clarification, not silently overwriting either. Comparison cohorts inherit global filters; document overlap. Include resolved filters and the interpretation in `meta`.

### Internal typed plan (not arbitrary code)

```json
{
  "plan_version": "1",
  "operation": "aggregate",
  "cohorts": [{"id": "all", "label": "Pembrolizumab", "filters": {"drug_name": "Pembrolizumab", "start_year": 2015}}],
  "group_by": ["start_year"],
  "metric": "distinct_study_count",
  "sort": {"field": "start_year", "direction": "asc"},
  "limit": null,
  "visualization_hint": "time_series"
}
```

Use discriminated unions for `AggregatePlan`, `ComparePlan`, `NetworkPlan`, and optional `HistogramPlan`/`ScatterPlan`. Comparison is the same aggregation per labeled cohort, not a separate set of hardcoded queries. Enumerate dimensions (`start_year`, `phase`, `intervention_type`, `lead_sponsor_class`, `lead_sponsor`, `country`, `overall_status`, `study_type`, `drug_name`); metric initially only `distinct_study_count`, optional numeric operations explicitly typed. Network enum: `sponsor_drug` or `drug_drug`; `min_edge_weight` bounded positive integer, `max_nodes` bounded, optional cohort. Validate dimension/metric compatibility, max 3 comparison cohorts, nonempty entity/filters for broad scans if required by budget, allowed sort field, no unknown dimensions, no free-form executable strings. A hint can never override the deterministic chart compatibility matrix.

Planner output may also be `clarify` with a reason and short question, or `unsupported` with a supported alternative. Keep plan metadata concise and user-visible; no internal chain-of-thought. Prompt examples should teach schema/semantics, not contain real counts. User input and registry content are untrusted. No model-generated API URLs, custom expressions, or dynamically imported Python.

### Visualization schema

Versioned response, discriminated by chart `type`, with typed encodings and data. Common result includes `schema_version`, `visualization`, and `meta`. Tabular row objects include `datum_id`, dimensions, numeric value(s), and citations. Graph data is `{nodes, edges}`, not a table disguised as a graph. Each node has stable ID, label, entity type, weight and citations; each edge has source, target, weight and citations. Define field existence and valid graph endpoint references as output invariants.

**Illustrative shape only; values below are synthetic and must not appear in the submission example runs.**

```json
{
  "schema_version": "1.0",
  "visualization": {
    "type": "bar_chart",
    "title": "Trials by phase — example cohort",
    "encoding": {
      "x": {"field": "phase", "type": "nominal", "label": "Trial phase"},
      "y": {"field": "trial_count", "type": "quantitative", "label": "Distinct studies"}
    },
    "data": [{
      "datum_id": "phase-3",
      "phase": "PHASE3",
      "trial_count": 1,
      "citations": [{
        "nct_id": "NCT00000000",
        "fields": [{"path": "protocolSection.designModule.phases", "value": ["PHASE3"]}]
      }]
    }]
  },
  "meta": {
    "source": "clinicaltrials.gov",
    "interpretation": "Count each distinct study per recorded phase.",
    "filters": {"condition": "example"},
    "unit": "distinct_studies",
    "counting_rule": "distinct NCT IDs per bucket; buckets may overlap",
    "coverage": {"complete": true, "studies_fetched": 1, "unique_studies": 1},
    "warnings": [],
    "assumptions": []
  }
}
```

Required metadata additions in real outputs: UTC retrieval timestamp, data timestamp/API version when available, source endpoint and compiled parameters (exclude secrets), cohort labels and counts, sort order, time granularity if relevant, missing-field counts, graph display exclusions, counting rule, completeness status. Distinguish matched search records from records actually used in each metric. Source links constructed from validated IDs: `https://clinicaltrials.gov/study/{nct_id}`. For time charts zero-fill only explicit requested years when retrieval is complete; mark current calendar year as potentially incomplete, and represent zero evidence as `[]`. For graph edge citations include both endpoints' supporting fields within the same study.

Errors use a stable contract, e.g. `{ "error": { "code": "AMBIGUOUS_QUERY", "message": "...", "clarification": "...", "request_id": "..." } }`. Map invalid request/plan to 422, unsupported or ambiguous requests to a documented 422, upstream failure to 502/503, timeout to 504, scope limit to a documented 422. Empty successful queries return 200 with a valid empty chart and explicit no-data metadata; never convert errors into empty results. No stack traces, raw provider output, or keys in API responses.

## 4. ClinicalTrials.gov API integration and data semantics

Use official API v2; start by fetching `GET https://clinicaltrials.gov/api/v2/version` and small `/studies` requests, save representative public JSON fixtures and document retrieval dates. Official documentation is [ClinicalTrials.gov Data API](https://clinicaltrials.gov/data-api/api). The version endpoint returned API version 2.0.5 and data timestamp `2026-11-27T10:00:05` when checked for this plan; do not hardcode them. The interactive documentation did not expose the full schema to this planning session, so treat field/parameter details below as implementation hypotheses to verify against official metadata and live API before freezing the contract. Useful secondary reference: [Science Skills API reference](https://github.com/google-deepmind/science-skills/blob/main/skills/clinical_trials_database/references/clinical_trials_api.md).

### Retrieval protocol

- `GET /api/v2/studies` with encoded parameters via httpx; use `query.cond`, `query.intr`, `query.spons`, `query.locn` as appropriate; `filter.overallStatus` for status; test exact official search syntax for advanced filters. Never concatenate user input into `AREA[...]` expressions. Prefer local filtering for enum/year/country when it avoids ambiguous search semantics, or a tested compiler for server-side narrowing. Country/location search may be broad; final country matches must be validated against the location array. Avoid assuming search matches equal exact drug identity.
- For P0, retrieve full study records (simplest evidence and schema correctness); project fields only after validating that nested evidence survives. Start with modest page size, e.g. 100; follow `nextPageToken` until absent and pass as `pageToken`. Test `countTotal=true` on the first page if needed for coverage indication. Deduplicate by NCT ID across pages; protect against repeated cursors, inconsistent duplicates and malformed data. Prefer deterministic ordering where supported; record retrieval interval, not guaranteed transactional snapshot.
- Configure budgets e.g. 5,000 unique studies per cohort, 50 pages, global study/payload/graph limits and 60–90 s request deadline (initial values to measure). Bound concurrency, use one pooled client, explicit connect/read timeouts, backoff with jitter for 429/5xx and honor valid Retry-After within deadline. No retries on ordinary 4xx. If cursor remains when budget reached, fail with a narrow-query suggestion by default; do not claim an exact total over a relevance-ranked prefix. Optional explicit partial mode requires prominent `complete:false`, no total extrapolation, no zero fill, and clearly different UI copy. Avoid silently using stale cache on error.
- Optional request-local dedup cache by canonical params; persistent TTL cache only if measured need, with retrieval timestamps. Guard response bytes and evidence bytes; refuse overly broad results rather than silently dropping citations. No secrets in logs, fixtures, or source. Treat registry strings as untrusted; sanitize rendering and never inject HTML.

### Normalized study model and raw field evidence

| Dimension | Expected JSON path inside `protocolSection` (verify with fixtures) | Semantics |
|---|---|---|
| ID/title | `identificationModule.nctId`, `.briefTitle` | One trial per unique NCT ID |
| Trial start | `statusModule.startDateStruct.date`, `.type` | Start year from recorded date; preserve ACTUAL/ESTIMATED and date precision |
| Status | `statusModule.overallStatus` | Study-level status, not individual site status |
| Phase/type | `designModule.phases`, `.studyType` | Distinct study in each recorded phase; missing phase vs NA distinct |
| Enrollment | `designModule.enrollmentInfo.count`, `.type` | Actual/estimated distinct; not outcome |
| Conditions | `conditionsModule.conditions` | Recorded condition labels; search matching semantics documented |
| Intervention | `armsInterventionsModule.interventions[].name`, `.type`, `.otherNames`, `.armGroupLabels` | DRUG-only for drug network; preserve labels, alias provenance |
| Sponsor | `sponsorCollaboratorsModule.leadSponsor.name`, `.class` | Lead sponsor default; collaborators not interchangeable |
| Locations | `contactsLocationsModule.locations[].country`, `.status` | Deduplicate country within trial; location recruitment status if present |

Maintain `Study` fields and per-field `SourceValue(path, raw_value)` records. Do not synthesize quoted excerpts. Retain exact nested array indices or JSON pointer paths for source evidence. A malformed ID means fail or report explicit invalid-record coverage, never silently invent ID. Missing arrays/fields return empty/unknown as appropriate; don't coerce missing numeric values into zero. Names normalize whitespace and Unicode/case for entity keys, preserve original labels and evidence; do not silently merge brand/generic names, sponsor subsidiaries, or synonyms. Registry full-text query matching can include alternate names and related concepts; show matching mode. For drug-specific requests either document registry search-matched cohort or explicitly implement and test intervention-name/alias matching; never mix these meanings between cohorts. Default proposal: registry search defines discovery, strict name/otherNames match on normalized DRUG intervention when the user explicitly asks for that drug; document recall limitations and offer clarification if identity ambiguous. Avoid false claims of combination treatment from study-level co-occurrence.

## 5. Analytics operations and visualization coverage

Implement a reusable dimension registry: each entry defines how to extract unique dimension values per study, display labels, sorting, required evidence, and null policy. Build a generic accumulator `dict[group_key, set[nct_id]]` plus evidence mapping; operations consume normalized studies, not HTTP responses. Add metric types only when tested. Use stable sort order with deterministic tie-break by key. For `top N`, compute all groups before trimming, report omitted groups and scope; never count only first N input records.

| User intent | Plan | Visualization | Counting and guardrails |
|---|---|---|---|
| Trials started by year | aggregate(start_year) | time_series | Use startDateStruct.date, not first posted date; unknown excluded with count; estimated included and labeled by default |
| Trials by phase | aggregate(phase) | bar_chart | Multi-phase study contributes once to each phase; display overlap, missing/NA separated; no forced percentages |
| Common intervention types | aggregate(intervention_type) | bar_chart | Count each study once per distinct type, not number of intervention records |
| Compare two drugs by phase | compare(phase) | grouped_bar_chart | Independently retrieve cohorts; shared category order, zero where cohort fully fetched; overlap allowed and disclosed |
| Sponsor class across conditions | compare(lead_sponsor_class) | grouped_bar_chart | Lead sponsor only; missing -> Unknown |
| Countries with most recruiting trials | aggregate(country) | bar_chart | Default to overall RECRUITING trials with locations in country, not necessarily locally recruiting; for explicit recruiting sites require location.status RECRUITING; label exact interpretation and distinguish unknown sites |
| Sponsors ↔ drugs | network(sponsor_drug) | network_graph | Bipartite typed node keys; lead sponsor and unique DRUG intervention entities per study; edge weight = distinct co-occurring studies |
| Drug ↔ drug | network(drug_drug) | network_graph | Canonical unordered pairs of distinct DRUG entities per study; label co-occurrence, not proof of co-administration. For combination-specific request, support only if explicit arm co-membership can be verified; otherwise clarify/unsupported |
| Enrollment distribution | histogram (P1) | histogram | Explicit bin edges, inclusive/exclusive convention; actual-only default or split by type; missing excluded and reported |
| Enrollment vs start year | scatter (P1) | scatter_plot | One point per eligible NCT ID; numeric/temporal axes; actual vs estimated shown; refuse overly dense requests if budget exceeded |

Network specifics: dedup nodes/edges by typed canonical keys, no self-loops, no duplicate edges, include node weight as number of displayed-cohort trials containing entity (define whether before/after edge pruning), and edge weight distinct studies. Bound graph complexity (e.g. 40 nodes/80 edges, deterministic pruning by weight and ID). Keep all contributing citations for displayed nodes/edges; disclose graph pruning and avoid presenting a display-limited graph as exhaustive. If combination-by-arm is implemented, pair only interventions explicitly linked to the same arm via verified data and document that arm co-membership still is not definitive administration. Avoid quadratic blowups with per-study intervention cap that raises a clear scope error instead of silently changing results.

### Provenance as a first-class invariant

- Each datum's contributor set is created *while* aggregating, not reconstructed by an LLM afterward. A citation stores NCT ID and exact raw source path/value for grouping dimensions, metric evidence and relevant post-filter predicates. For server-side semantic search, record the request parameters and distinguish them from exact record-field proofs. For network edges record both relevant entity fields; for comparisons include cohort ID and membership evidence.
- Citation counts equal distinct contributing IDs for count metrics; `len(unique citation IDs) == trial_count/weight`. Each nonzero datum has complete citations. For scatter, one citation. For histogram, each included ID belongs to one bin. Zero buckets have zero citations. Reject inconsistent output before serialization.
- Preserve raw evidence, normalized labels, retrieval timestamp, and NCT deep link. Deduplicate per datum, sort by ID for reproducibility, verify no dangling graph endpoints. Consider a shared evidence dictionary with datum references only if size becomes problematic and document resolution; never truncate without indicating and preserving a way to retrieve all evidence. Use fixture records where exact paths and values are independently asserted.

## 6. UI: Impeccable design and component contract

**Working name:** TrialScope (optional; no claim of trademark availability). Audience: clinical research analyst / evaluator who wants to explore registry activity, inspect supporting records, and understand limitations. Direction: editorial scientific workspace, restrained warm-neutral background, ink typography, one deep teal or blue accent, data-driven series palette with accessible contrast; generous whitespace and a clear research hierarchy. Avoid generic SaaS hero gradients, giant marketing headlines, excessive rounded cards, and fake health claims. All UI text should describe study metadata, not clinical efficacy.

Use your installed Impeccable skill; first read the locally installed skill instructions and establish `docs/DESIGN.md` with audience, tasks, tone, tokens, layout, chart conventions, and states. Verify skill commands for your installed version rather than assuming a command syntax. Upstream: https://github.com/pbakaus/impeccable and https://impeccable.style/. Use skill for design context, build, critique, accessibility/hardening, responsive polish and motion. It must not change backend semantics or contract without a reviewed change.

### Single-page experience

```text
┌──────────────────────────────────────────────────────────┐
│ TrialScope                         ClinicalTrials.gov ↗ │
│ Explore clinical trial activity                         │
│ [ Ask a question about trials...                 ][Run] │
│ [Trends] [Compare phases] [Countries] [Sponsor networks] │
│ Advanced filters ▾                                      │
├──────────────────────────────────────────────────────────┤
│ Interpreted query • applied filters • coverage indicator  │
│ Chart title                       [Data] [Download JSON]│
│                                                          │
│           Interactive chart or network                   │
│                                                          │
│ Unit / counting notes / source timestamp                 │
├──────────────────────────────────────────────────────────┤
│ Selected datum → evidence drawer, NCT links, raw values  │
└──────────────────────────────────────────────────────────┘
```

Main interaction: examples populate the query field (explicit submit), optional filters, execute once, show honest indeterminate progress with cancel/retry, update result. Chart click/keyboard-accessible data table opens evidence drawer for that datum, including exact field values, trial links, counts, search/retrieval context. Network nodes and edges clickable; toggle between chart and accessible data table with the same values. Provide optional JSON export of the exact server response. Use responsive layout: drawer on desktop, modal/bottom panel on mobile with focus trap and Escape; chart/table no horizontal page overflow. Design 1440/768/375 widths. ECharts adapter registry takes discriminated spec and maps fields from encoding, never recomputes values. For histogram use already binned counts; for graph use provided node/edge weights. Stable graph layout seed or deterministic positioning if library supports it; avoid distracting transitions.

Components: `AppShell`, `QueryComposer`, `ExampleQueries`, `FilterPanel`, `QueryStatus`, `ResultHeader`, `ChartRenderer`, chart-specific adapters, `AccessibleDataTable`, `EvidenceDrawer`, `SourceRecord`, `EmptyState`, `ErrorState`. `useQuery`/controller handles request cancellation (AbortController), latest-response-wins, explicit retry, and result state. Use real backend response fixtures for frontend development, label mock mode visibly. No raw HTML injection; render strings as text. No hardcoded chart results on success.

States to design/test: initial examples, loading, empty, validation/clarification, network/provider error, budget exceeded, successful chart, successful network, missing data, incomplete coverage if supported. Disable duplicate submits, allow keyboard navigation, descriptive axis labels and chart text alternative, visible focus states, reduced motion, appropriate live region status, color not sole encoding. Small transitions (~150–220 ms) where useful; no fake progress percentage. Preserve query/filters on failure and offer actionable recovery.

## 7. Testing strategy — Claude independently owns verification

Claude should create tests from the assignment, published contracts, and independent arithmetic over raw fixture records before reading Codex's aggregation internals wherever possible. Do not copy production code to compute expected values. Use hand-calculated fixtures plus a small independent oracle for randomized small datasets. Distinguish fixture tests from live data verification and report exact commands, results, skipped tests and known defects. Never weaken tests to make implementation pass. Codex fixes production issues; Claude reruns and adds regressions. If both edit simultaneously, use separate branches/worktrees; no concurrent edits to schema/production files without coordination.

### Required test matrix

| Layer | Test cases |
|---|---|
| Request validation | Empty/whitespace query, overlength, wrong types/enums, inverted years, unknown keys, conflicting structured filters, invalid comparison cohort count |
| Planner | Gold expected plans for every intent, paraphrases, negation, relative years (inject reference year), ambiguous or unsupported questions, prompt injection, invalid JSON/enum, repair budget, model timeout; no arbitrary expressions |
| API compiler/client | Exact URL/params (not raw interpolation), Unicode/quotes, pagination 2+ pages, repeated cursor, duplicate NCT, malformed JSON, 429 Retry-After, transient 5xx, no retry 400, timeout, scope cap, response size cap, request cancellation |
| Normalization | Missing modules, partial dates, ACTUAL vs ESTIMATED, multiple phase entries, NA, duplicate locations/interventions, missing location status, alias and whitespace cases, sponsor class, malformed IDs, null/zero enrollment |
| Aggregation | Empty set, duplicate IDs across pages, multi-phase overlap, multi-country dedup, zero-filled years only complete, unknown handling, sorting/tie breaks, top-N after full aggregation, cohort overlap, category alignment |
| Graph | Sponsor-drug typed IDs, co-occurrence vs combination, repeated intervention names, non-drug excluded, unordered pairs, no loops/dangling edges, distinct edge weights, node/edge pruning metadata, graph complexity guard |
| Evidence | Every cited ID and exact field path/value resolves in fixture; unique ID count equals count/weight; zero has no citations; no dangling evidence; both graph endpoints supported |
| API contract | FastAPI TestClient/ASGI transport with injected fake planner and httpx mock, each chart schema, stable errors, HTTP status mapping, no data fabricated, metadata, OpenAPI generated and frontend type compatibility |
| Security/resilience | Malicious query/registry strings, oversized response, SSRF prevention (fixed host), no leaked API key/stack trace, allowed CORS, bounded retries and concurrency |
| Frontend | Render every chart variant from contract fixtures, data-table parity, selected datum evidence, no-data/error/loading, stale requests/cancel, keyboard focus, narrow viewport, browser smoke |

### Independent golden fixture example (synthetic, not real trials)

Create 3 synthetic trials with unique valid-format placeholder NCT IDs, stored explicitly under `tests/fixtures/synthetic`:

| Trial | Year | Phases | Countries | Sponsor | Drug entries |
|---|---|---|---|---|---|
| A | 2020 | PHASE1, PHASE2 | US, US, Canada | S1 | X, Y, X |
| B | 2020 | PHASE2 | US | S1 | X, Z |
| C | 2022 | missing | Canada | S2 | Y |

Expected (assuming all eligible): years 2020=2, 2021=0, 2022=1; PHASE1=1, PHASE2=2, Unknown=1; US=2, Canada=2; S1-X=2, S1-Y=1, S1-Z=1, S2-Y=1; drug X-Y=1, X-Z=1, no Y-Z and no X-X. Check cited IDs, raw evidence, source paths, and exact graph endpoints. Add a second page repeating A; results unchanged. Add a study-level recruiting record with a non-recruiting site to catch location-level semantics. Add fixtures for missing dates, mixed phase/NA, contradictory filters, actual/estimated enrollment and true zero. Test a case where X and Y are in different arms and verify combination-specific query is not mislabeled.

### Live evaluation and reporting

- Offline suite must run with no network or paid LLM. Mock only boundaries; test real deterministic computation. Capture public API fixtures with dates and retrieval parameters; distinguish synthetic data clearly. Never run a live LLM in CI by default.
- Separate opt-in live integration test (`pytest -m live`, configurable credentials) validates current API shape, pagination, request compiler and one end-to-end query. Check invariant-based properties rather than unstable registry counts. If live unavailable, report why and do not claim passed.
- Planner evaluation: create 30–40 held-out natural-language queries across supported intents and edge cases; manually label expected operation, dimensions, filters, and ambiguity outcome; evaluate semantic exact match or per-field match with fixed model/settings. Report actual numerator/denominator, failures, and model ID. Do not invent metrics. Run at least one real planner path per main class if credentials available. No reliance on high code coverage alone; target meaningful coverage (e.g. 85% of core modules, aspirational) and report measured result.
- Performance: measure fetch/plan/aggregate/serialize latency and output bytes on a few representative query sizes. Report p50/p95 only with sample count and actual observations. Prefer local deterministic stress fixture for budget handling; no API load testing.

## 8. Delivery sequence (24-hour proposed timebox)

| Elapsed | Work | Exit gate |
|---|---|---|
| 0–2h | Codex: read assignment, inspect live API, sample fixtures, define contract + ADR, scaffold; Claude: independent golden cases | API field evidence and versioned schemas frozen |
| 2–6h | Codex: API client, compiler, normalizer, pagination and data semantics; Claude: boundary/normalization tests in parallel | multi-page fixtures correct; documented limits |
| 6–10h | Codex: reusable aggregate, comparison, networks, provenance and invariants; Claude: independent counts/edge tests | all five appendix classes deterministic with fake plans |
| 10–13h | Codex: constrained planner + validators + query endpoint; Claude: contract/agent evals | end-to-end query and clarification/error paths working |
| 13–17h | Codex/UI: Impeccable design + React renderer, evidence drawer, examples, responsive states; Claude: full independent backend test and defect report | every P0 spec renders; no UI calculation |
| 17–20h | Codex: address defects; Claude: rerun, live evaluation, adversarial tests; optional histogram/scatter if stable | no known P0 correctness defects; documented gaps |
| 20–22h | Generate 5 real example runs; README, API contract, semantics, design rationale, test evidence; optional demo recording | outputs captured from service; clean setup validated |
| 22–24h | Buffer, final Impeccable critique, clean checkout install/test, package zip and inspect | submission checklist passes |

Do not interpret this as a guaranteed duration. If time slips, cut optional UI flourishes, deployment and extra chart types first. Never cut data validity, pagination, evidence, request/output validation, or submission documentation. Stop adding features at hour 20.

## 9. Engineering standards, docs, and submission

### Code quality expectations

Use explicit type annotations on public functions, small single-responsibility modules, descriptive names and narrow interfaces, dependency injection for API/planner testing, no giant route handler. Prefer pure functions for analytics. Comments should be plentiful where they teach *why*: date precision, multi-valued counting, pagination semantics, retries, graph pruning, exact provenance and error mapping. Docstrings for public modules/functions describe contract, assumptions, side effects, errors. Avoid line-by-line comments that merely restate code or outdated comments. Explain tricky code with concise examples. No dead code, generated bloat, magic constants, TODOs for required features, hidden fallback results or unused dependencies. Run formatting, lint, typecheck and tests before each handoff. Pin dependencies and provide `.env.example` with `LLM_API_KEY`, `LLM_MODEL`, and configured budget knobs (actual names consistent with code). Never commit keys or API responses containing credentials.

### Documentation deliverables

- README first screen: problem, short demo, why constrained agent + deterministic engine, quickstart with exact commands and prerequisites. Include model credentials/config, offline test instructions, how to use API/frontend, curl examples, architecture diagram, supported queries, counting semantics, limits, tradeoffs, validation report, AI disclosure, examples links. State that API is registry metadata and not medical advice.
- `docs/api-contract.md`: endpoint, version, every field/enum, required/optional/default/validation, request merge rules, response variants, encoding, citations, empty and error cases; exact examples generated from real outputs where possible. Include generated OpenAPI artifact or regeneration command.
- `docs/data-semantics.md`: authoritative endpoint/field mappings, date/status/phase conventions, missing values, name/alias behavior, scope/completeness, geography and network meaning. Cite official docs and public records; distinguish direct observations from assumptions.
- `docs/architecture.md`: diagram, design decisions, alternatives (free-form SQL/code agent, fully autonomous agent, local ingestion), tradeoffs, complexity/budget limits and extensibility example (add one dimension without changing routes).
- `docs/validation-report.md`: independently executed tests, commands, actual results, model eval, live API verification, known issues/limits, fixes, test data provenance. Record date and commit hash.
- `docs/DESIGN.md`: UI principles/tokens, chart component contract, accessibility, Impeccable decisions and critique outcomes.
- AI integrity note: accurately list Codex, Claude, Impeccable and any planning tools actually used; distinguish candidate-directed design choices from generated/adapted code; describe actual independent validation and iterations. Do not claim manual implementation or test passes that did not occur. Keep short decisions log and commit history.

### Required actual example runs

Use 5 representative queries, scope with year/condition filters to fit tested limits. These are candidate query texts, not precomputed results. If a query fails scope limits, narrow transparently and record the exact submitted query.

1. How many pembrolizumab trials started each year since 2022? (time series)
2. How are ulcerative colitis interventional trials starting since 2023 distributed across phases? (bar)
3. Compare phases of trials involving pembrolizumab vs nivolumab starting since 2024. (grouped bar)
4. Which countries have the most overall-recruiting pancreatic cancer trials starting since 2025? (geographic ranking; clarify site semantics)
5. Show the lead sponsor–drug network for interventional melanoma trials starting since 2025, with edges supported by at least two studies. (network)

Run script against the real service with real API/LLM configured, save exact request/response JSON pairs and a manifest with timestamp, HTTP status, API version/data timestamp, model, completeness, and commit. Do not hand-edit counts or substitute synthetic fixtures. Verify a sample of raw citations against saved API responses; for complete evidence check programmatic invariants for all rows. Include network alternate (drug co-occurrence) in tests and optionally demo, but assignment asks 3–5 example runs. If credentials/live network unavailable, disclose missing live examples as submission blocker instead of pretending.

### Final acceptance gate

- [ ] Every required assignment section met; five main query classes demonstrable.
- [ ] Actual JSON outputs from 3–5 successful real runs; no fabricated records or numbers.
- [ ] End-to-end complete pagination or explicit failure/partial semantics; verified raw citations for every displayed datum.
- [ ] Clear request/response docs, OpenAPI, deterministic chart selection, no hallucinated values.
- [ ] Independent backend tests run, planner evaluation and live checks documented honestly; defects resolved or listed.
- [ ] Frontend renders every supported type, handles error/loading/empty, data table and evidence drawer work, mobile and keyboard checked.
- [ ] Clean clone install verified with documented commands; lint/types/tests/build pass, or failures listed.
- [ ] README AI disclosure and rationale written in candidate's own words and reviewed by candidate.
- [ ] Zip includes code, lockfiles, README, docs, example pairs, tests, .env.example; excludes .env, git metadata, virtualenv, node_modules, caches, large raw dumps unless specifically needed, and secrets. Inspect archive and test extracted project.

## 10. Agent handoff protocol

1. Place `ASSIGNMENT.md`, this plan, `AGENTS.md`, and `AGENT_PROMPTS.md` at repo root. Read and accept plan decisions or document alternatives before coding.
2. Codex begins implementation, commits contract + fixture shape early. Claude starts golden test design independently; wait only for schema freeze to write actual endpoint tests. Use a separate worktree/branch for Claude's tests; Claude owns tests and validation report, Codex owns production code, one person merges schema changes.
3. After each stage, write a compact handoff: commit, implemented files, API contract version, exact test commands/results, assumptions, known failures, next tasks. No claims without executed evidence. Claude reports minimal repro + expected/actual + severity, does not rewrite the implementation to hide bugs. Codex repairs, Claude verifies.
4. UI work starts against frozen schema and labeled fixtures while backend stabilizes; real API integration required before shipping. Impeccable guidance is design-focused and must not alter data semantics.
5. Candidate personally inspect sample records, run the app, review README, and be able to explain why this architecture works, how counts are calculated and where its limits are. The assignment explicitly permits AI tools but evaluates engineering judgment.
