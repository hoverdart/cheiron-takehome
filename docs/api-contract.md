# API contract v1

`GET /healthz` returns `{"status":"ok"}` without network access. `POST /api/v1/query` accepts JSON and returns a versioned visualization. `GET /docs` and `GET /openapi.json` expose the HTTP contract. [HTTP schema](openapi.json) and [planner schema](plan.schema.json) are generated from the same models.

## Request

`query` is a required question of 1–2,000 characters. `filters` is optional and defaults to an empty object. Unknown keys, control characters and whitespace-only strings are invalid.

| Field in filters | Type and meaning |
| --- | --- |
| `drug_name` | Optional plain name, up to 200 characters. Registry intervention search, then exact normalized name or recorded alias of a `DRUG` or `BIOLOGICAL` intervention. |
| `condition` | Optional plain name, up to 200 characters. ClinicalTrials.gov condition search. |
| `sponsor` | Optional plain name, up to 200 characters. Exact normalized lead sponsor after registry sponsor search. |
| `country` | Optional plain name, up to 200 characters. Exact normalized registry site country. |
| `phases`, `statuses` | Optional enum arrays, OR within a field. Empty array means any. See OpenAPI for values. |
| `start_year`, `end_year` | Optional inclusive integer bounds in 1900–2100 for recorded study start year. |
| `study_type` | Optional `INTERVENTIONAL`, `OBSERVATIONAL` or `EXPANDED_ACCESS`. |

Structured and question filters intersect. Scalar conflicts, nonoverlapping enum sets and empty date intersections produce `AMBIGUOUS_QUERY`. A plan with no cohort constraint also produces `AMBIGUOUS_QUERY` before retrieval. A phase, status, study-type or lead-sponsor filter does not count when the plan groups by that same field (for example phase cohorts compared by phase). A year grouping requested on completion, posting, registration or results dates produces `UNSUPPORTED_QUERY`, because year bins use the recorded start date. Drug–drug requests worded as same-arm, administered-together or combination questions produce `AMBIGUOUS_QUERY`, offering study-level co-occurrence instead. Global filters also apply to each comparison cohort. Plain names exclude unsupported search punctuation, including double quotes, backslashes, wildcards, braces and brackets.

## Response

`schema_version` is `1.0`. `visualization` is discriminated by `type`. `meta` describes coverage and how to read the result.

| Type | Data and rendering |
| --- | --- |
| `bar_chart` | Rows with one cohort. |
| `grouped_bar_chart` | Rows aligned to the same categories across cohorts. |
| `time_series` | Rows with integer start years, optionally across cohorts. |
| `network_graph` | `data.nodes` and `data.edges`. IDs are opaque. `encoding` names the ID, label, group, weight and endpoint fields. |

For tabular specs, `encoding.x` names the category field and its nominal, ordinal or year type. `encoding.y` names the count field. When present, `encoding.series` names the display label for cohorts. Use `category_key` and `cohort_id` for keys, `meta.category_order` for ordering and `datum_id` for selecting evidence. Rows have `trial_count`. Nodes and edges have `weight`. Each has inline `citations` with the contributing NCT ID, study URL and exact raw field values. Paths are JSON Pointers relative to one returned study object. A zero has an empty citation array. Clients can display counts directly.

`meta` includes the source endpoint and index version, retrieval interval, planner model, resolved modes, ordering, coverage, missing dimension counts and warnings. Per-cohort `params` are the initial query parameters. Cursor values are omitted. Graph metadata gives the total observed graph and exclusions. `complete=true` means every cohort search cursor was consumed and passed consistency checks. `no_data=true` means the requested visualization has no positive data points under its reported rules.

| HTTP | Code |
| --- | --- |
| 422 | `INVALID_REQUEST`, `INVALID_PLAN`, `AMBIGUOUS_QUERY`, `UNSUPPORTED_QUERY`, `SCOPE_LIMIT` |
| 502 | `REGISTRY_ERROR`, `REGISTRY_CHANGED` |
| 503 | `PLANNER_UNAVAILABLE`, `BUSY` |
| 504 | `TIMEOUT` |
| 500 | `INTERNAL_ERROR` |

Errors use `{"error":{"code":…,"message":…,"request_id":…,"clarification":…}}`. `clarification` is nullable. Empty successful queries use HTTP 200. Read [data semantics](data-semantics.md) for search, missing fields and graph interpretation.

## Implementation handoff

The planner protocol receives the typed request, a UTC reference year and nullable repair feedback. The OpenAI adapter sends the model the question text and only the *names* of supplied structured filters, never their values, so the model cannot substitute a structured value for one stated in the question; deterministic intersection then detects real conflicts. Repair feedback names failing plan fields and rules without echoing candidate values. Its candidate is validated against `Plan` and semantic rules before retrieval. The registry protocol returns complete raw projected study objects, page count and first-page total, or raises a typed service error. Inject either boundary using `app.main.create_app(planner=…, registry=…)`. External callers use the natural-language endpoint.

## Planner shape and default ordering

The planner emits `plan_version="1"` and `metric="distinct_study_count"`. Aggregate plans choose one `dimension`. Compare plans also give two or three distinct labeled cohort definitions. Network plans select `sponsor_drug` or `drug_drug` and may set `min_edge_weight` from 1–100. The default threshold is 1. Each plan can apply shared filters. Plans that need clarification or request unsupported analysis produce a typed error before retrieval.

Time series sort by ascending year. Country tables default to descending study count. Other tables default to ascending category key, with standard ordinal phase ordering and `Unknown` last. `count_desc` ties keep that ascending order. An explicit `limit` from 1–100 restricts displayed table categories after aggregation. Time series and networks have separate display rules and do not accept that limit.

`meta.cohorts[].studies_fetched` includes repeated records on the cursor chain. `registry_total` and `unique_studies` count unique search matches before local eligibility checks. `eligible_studies` counts the surviving candidates. `missing_dimension` counts eligible studies with no extractable bucket or graph relationship. Studies shown in an `Unknown` row (missing phase, sponsor, sponsor class, status or study type) are included in this count. See [budgets and retry rules](architecture.md#operational-limits).
