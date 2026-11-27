# API contract v1

`GET /healthz` returns `{"status":"ok"}` without network access. `POST /api/v1/query` accepts JSON and returns a versioned visualization. `GET /docs` and `GET /openapi.json` expose the HTTP contract. [HTTP schema](openapi.json) and [planner schema](plan.schema.json) are generated from the same models.

## Request

`query` is a required question of 1–2,000 characters. `filters` is optional and defaults to an empty object. Unknown keys, control characters and whitespace-only strings are invalid.

| Field in filters | Type and meaning |
| --- | --- |
| `drug_name` | Optional plain name, up to 200 characters. Registry intervention search, then exact normalized DRUG name or recorded alias. |
| `condition` | Optional plain name, up to 200 characters. ClinicalTrials.gov condition search. |
| `sponsor` | Optional plain name, up to 200 characters. Exact normalized lead sponsor after registry sponsor search. |
| `country` | Optional plain name, up to 200 characters. Exact normalized registry site country. |
| `phases`, `statuses` | Optional enum arrays, OR within a field. Empty array means any. See OpenAPI for values. |
| `start_year`, `end_year` | Optional inclusive integer bounds in 1900–2100 for recorded study start year. |
| `study_type` | Optional `INTERVENTIONAL`, `OBSERVATIONAL` or `EXPANDED_ACCESS`. |

Structured and question filters intersect. Scalar conflicts, nonoverlapping enum sets and empty date intersections produce `AMBIGUOUS_QUERY`. Global filters also apply to each comparison cohort. Plain names exclude unsupported search punctuation, including double quotes, backslashes, wildcards, braces and brackets.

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

The planner protocol receives the typed request, a UTC reference year and nullable repair feedback. Its candidate is validated against `Plan` and semantic rules before retrieval. The registry protocol returns complete raw projected study objects, page count and first-page total, or raises a typed service error. Inject either boundary using `app.main.create_app(planner=…, registry=…)`. External callers use the natural-language endpoint.
