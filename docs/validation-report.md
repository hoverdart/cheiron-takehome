# Independent validation report

**Author:** Claude (independent QA, not a co-author of the production backend) · **Date:** 2026-11-27
**Production code under test:** `58c5e49` (`main`) for the initial review; the [remediation](#remediation) section covers fixes applied afterwards at the candidate's request on branch `qa/independent-tests` (uncommitted at the time of writing).
**Environment:** macOS (Darwin 25.6, arm64), Python 3.12.13, uv 0.11.2, FastAPI 0.135.1, Pydantic 2.12.5, httpx 0.28.1, pytest 9.0.2, coverage 7.10.7 (ad hoc, not locked).

## Remediation

At the candidate's request, Claude fixed all six defects after the initial review, departing from the Codex-owns-production split recorded in `AGENTS.md`. Each fix has an offline regression test and a mutation that reverts it; the suite detects all of them.

| Defect | Fix | Evidence after fix |
| --- | --- | --- |
| D-1 biologics excluded | `DRUG_TYPES = {DRUG, BIOLOGICAL}` in `studies.py`, used for cohort eligibility, drug buckets and graph nodes; interpretations and warnings name both types; citations keep the `type` field | Live: pembrolizumab 2024 cohort 157 eligible (was 114), all 43 BIOLOGICAL-only records counted. Melanoma 2025 network: 340 relationships (was 221), 1,440 witnesses verified |
| D-2 conflict dropped | The OpenAI adapter sends the question and only the names of supplied structured filters; the prompt requires copying every value the question names, with an example | adv-05 passed 6/6 and 3/3 in reruns, plus the final full run. An intermediate version that withheld values without the prompt change made it worse (0/6), so both parts are needed |
| D-3 completion dates | Deterministic guard: `start_year` plans whose question names completion, posting, registration or results dates, without start wording, are `UNSUPPORTED_QUERY` | adv-07 3/3 reruns plus the final run; 5 offline paraphrases rejected, 3 neighbouring questions still answered |
| D-4 repair degradation | Prompt states the 160-character clarification limit and the null fields of network plans; repair feedback lists failing field locations and Pydantic messages, masking unknown keys and never echoing values; network and table messages reworded | adv-02 3/3 reruns plus the final run |
| D-5 unscoped plans | Plans with no constraint are `AMBIGUOUS_QUERY` before retrieval. A filter that fixes the counted bucket (phase, status, study type or lead sponsor cohorts grouped by that same field) does not count as a constraint; year ranges, countries and drugs do, because their breakdowns stay informative | adv-08 6/6 after the guard was generalised. The first version only caught empty plans; live runs showed the model inventing "Phase 1 vs 2 vs 3" cohorts in 6 of 8 runs. A first generalisation also refused year-range trends, caught by the smoke script, and was narrowed |
| D-6 combination paraphrases | Guard regex widened (given/taken/used together, co-prescribed, concomitant, in combination, combined with, drug combinations) | 7 offline paraphrases rejected; co-occurrence wording still answered |

The ambiguities A-1 to A-5 are now documented in `api-contract.md`, `data-semantics.md` and `architecture.md`; no behaviour changed for them. `scripts/check_smoke.py` plans gained a synthetic condition because unscoped plans are now refused.

**Results after remediation**

| Check | Result |
| --- | --- |
| Offline suite | **557 passed, 0 failed**, 11 live skipped |
| Branch coverage | **97%** (1,299 statements, 432 branches) |
| Mutation check | **31/31** (24 original plus 7 that revert each fix) |
| Production gates | ruff, mypy strict, smoke script and schema export pass; committed schemas unchanged |
| Live registry | **5/5**, including the D-1 regression |
| Planner evaluation, final code | **40/40** in one full run at 23:18 UTC ([raw](../backend/tests/evals/results/planner-eval-2026-11-27-after-fixes.json)), up from 35/40. Not every case is stable: dist-04 (compare vs aggregate for "interventional versus observational", never filed as a defect) passed only 3/6 in reruns, and a full run on an intermediate version of the guards scored 39/40 for that reason. An earlier intermediate full run is kept in `planner-eval-2026-11-27-intermediate.json` |
| Committed examples | **Regenerated and 5/5 replayed.** Captured from service commit `c0f5ffe` on registry index 2026-11-27T10:00:05; the capture script's audit and my independent replay both passed, with 12,451 cited field values resolved and every count, node and edge recomputed by the oracle. With BIOLOGICAL included, example 01 rose from 633 to 850 eligible studies; 03 rose from 348 to 469 (pembrolizumab) and from 142 to 183 (nivolumab); the 05 graph rose from 293 to 372 edges (13 shown at weight ≥ 2). 02 and 04 have no drug filter and are unchanged in substance |

## Summary of the initial review

| Check | Result |
| --- | --- |
| Offline suite, no API keys, sockets blocked | **523 passed, 0 failed**, 11 opt-in live tests skipped (2.2 s) |
| Branch coverage of `backend/app` (offline suite) | **97%** (1,279 statements, 426 branches; 32 statements missed) |
| Mutation check (24 injected single-line production bugs) | **24/24 detected** after closing 2 gaps the first run found |
| Live registry tests (public API, no credentials) | **5/5 passed** |
| Independent replay of the 5 committed examples | **5/5 passed**: 10,450 cited field values resolved, every displayed count, node and edge recomputed |
| Real-model planner evaluation (`gpt-4.1-mini`, 40 held-out cases) | **35/40** strict match; correct outcome type 36/40 |
| Defects found | 0 critical/high, 2 medium, 4 low (below; all since fixed) |

Overall, the deterministic part of the pipeline (compiler, pagination, normalization, aggregation, graphs, provenance, error contract) behaved correctly under every independent check. The material risks are semantic and agent-side. The drug-identity rule excludes biologics (D-1). When the question and a structured filter name different drugs, conflict detection depends on the model, which sometimes drops the question's value (D-2).

## How to reproduce

```sh
uv sync --project backend --locked --python 3.12
cd backend
env -u OPENAI_API_KEY uv run --locked pytest                    # offline suite
uv run --locked ruff check tests && uv run --locked ruff format --check tests
env -u OPENAI_API_KEY uv run --locked --with coverage==7.10.7 coverage run --branch --source=app -m pytest -q
uv run --locked --with coverage==7.10.7 coverage report
RUN_LIVE_REGISTRY=1 uv run --locked pytest -m live tests/live -v -s   # public API, no key
RUN_LIVE_PLANNER=1 PYTHONPATH=. uv run --locked python tests/evals/planner_eval.py \
    --out tests/evals/results/planner-eval.json                       # paid model calls
```

The only change outside `backend/tests/` and this report is a `[tool.pytest.ini_options]` block in `backend/pyproject.toml` (test paths, import path and the two opt-in markers).

## Independence and test design

I wrote expectations before reading any analytics internals (`tables.py`, `networks.py`, `dimensions.py`, `studies.py`, `service.py`). They come from `ASSIGNMENT.md`, `IMPLEMENTATION_PLAN.md` §7, `docs/api-contract.md` and `docs/data-semantics.md`. Before that point I read only the frozen schemas, the two injection protocols and the boundary adapters' constructors. I read the internals afterwards, for adversarial review and to choose mutation sites.

- **Only boundaries are faked.** Most tests run the real FastAPI app via `create_app(planner=…, registry=…)`. The client and LLM adapter run on `httpx.MockTransport`. Normalization, analytics, provenance and serialization are always production code.
- **Golden example.** This is the plan's 3-study fixture (`tests/fixtures/synthetic/golden_three.json`, labeled synthetic). It adds an overall-recruiting study whose only site is not recruiting, month precision, an untyped date and a non-drug intervention. All expected values are written literally in `test_golden.py`, with the derivation in comments.
- **Independent oracle.** `tests/oracle.py` is a deliberately naive restatement of the documented rules over raw dicts. `test_oracle_property.py` compares it with the engine on 12 seeded random cohorts across 6 dimensions, recruiting-site mode and both graph kinds. The same oracle recomputes the live examples.
- **Provenance checker.** `conftest.assert_provenance` resolves every cited JSON Pointer (RFC 6901) in the raw record actually served and requires exact JSON equality. It checks that the count equals the number of distinct cited IDs, that zero buckets cite nothing, and that graph edges have both endpoints. Each edge's studies must be a subset of both endpoints' studies. Semantic witness checks confirm, for example, that a recruiting-site citation cites the country and the RECRUITING status of the same location index.
- **Offline is enforced.** An autouse fixture makes socket `connect`/`getaddrinfo` raise for every non-live test.

### Matrix coverage

| Layer (plan §7) | File(s) | Tests | Notes |
| --- | --- | --- | --- |
| Request validation | `test_request_contract.py` | 49 | Empty/whitespace/overlength/control chars, wrong types, unknown keys, bad enums, inverted/out-of-range/strict years, search punctuation including NFKC full-width quotes, 64 KiB body, non-JSON. Rejected requests never reach planner or registry. |
| Planner validation and merge | `test_plan_validation.py` | 54 | 23 invalid candidates each get exactly one repair, then `INVALID_PLAN` before retrieval. Covers semantic incompatibility, cohort count and distinctness, 9 conflict kinds, intersection, combination guard and reference year. |
| Planner adapter | `test_provider.py` | 32 | No key or bad model ID makes no HTTP call. Strict closed schema, fixed host, `store:false`, no tools, injection kept in user data. Covers HTTP/timeout/oversize/gzip/malformed/refusal mapping and repair on truncation. |
| Compiler and client | `test_registry_client.py` | 77 | Quoted terms, typed `AREA[...]` only, re-validation of unchecked input, cursor replay, dedup, repeated cursor, conflicting duplicate, total mismatch, malformed pages and IDs. Retry-After (seconds and HTTP date), 5xx retry, no 4xx retry, timeout→504, redirect refusal, cancellation, page/study/byte caps, fail-fast on oversized total, pacing (virtual clock). The public fixture pages are replayed end to end. |
| Normalization and eligibility | `test_normalization.py` | 41 | Missing modules, NA vs missing vs `[]`, partial and invalid dates, inclusive bounds, future estimates, country/status co-location, local filters, DRUG name/alias matching, exact sponsor, NFKC/case/space keys, brand vs generic, hostile strings returned verbatim, malformed IDs, empty results. |
| Aggregation, comparison, graphs | `test_golden.py`, `test_oracle_property.py` | 23 + 108 | All plan §7 golden values. Covers zero-fill only for closed ranges, actual-date mode, overlap, registry over-match, alignment, global filter inheritance, top-N after full aggregation (non-tie), order independence, min_edge_weight disclosure. |
| Consistency and output guards | `test_consistency.py` | 19 | Conflicting duplicates and totals at the protocol boundary, studies that change between cohorts, shared-search cache, sponsor-less studies, and an eligibility witness for every active filter. The response models refuse count/citation mismatch, bad citation IDs/URLs, dangling, self-loop and duplicate edges. |
| API contract and resilience | `test_api_contract.py` | 22 | Committed OpenAPI and plan schema equal the generated ones. Covers every chart type, the status/code table, opaque 500s, version change → `REGISTRY_CHANGED`, deadline → 504 with cancellation, admission limit → `BUSY` and recovery, liveness under load, disconnect cancellation and the response byte budget. |
| Security and resource bounds | `test_resource_bounds.py` + above | 8 | Candidate cap across cohorts, drugs per study, memberships, table rows, citation bytes (each confirmed by its own message), node and edge display caps with disclosure, determinism. |
| Example integrity | `test_examples_offline.py` | 6 | Manifest hashes and sizes, schema, count/citation invariants. |
| Planner gold set | `evals/` | 85 | 40 labels pass production validation when realized; scorer negative control. |
| Frontend | none | 0 | No frontend exists in this checkout. |

### Corrections to my own tests

These were my errors, and I made no change to production: ReadTimeout maps to 504 `TIMEOUT` as the contract table says, the start-year witness is the whole `startDateStruct` object, and two request-validation cases had a scripted plan that legitimately conflicted with the structured filter. The first live run failed because my independent fetcher had no 429 backoff, so I added one. For invalid start dates, the test now accepts the two contract-compatible outcomes and still rejects a 500 or any year bucket for the bad record (ambiguity A-1).

### Mutation check

`24/24` mutants are detected. They cover counting records instead of studies, zero-fill off by one, reversed ranking, a dropped DRUG type check, recruiting-site semantics, exclusive end years, case-sensitive keys, forced ACTUAL dates, missing witnesses, graph metadata, node and drug caps, repeated cursors, conflicting duplicates, truncated chains, 4xx retry, oversized-total fail-fast, ignored conflicts, unioned enums, an extra repair, the combination guard, version change and admission. The first run missed reversed top-N ranking (my fixture was a tie) and an ignored node cap (no fixture had more than 40 nodes), so I added tests for both. The script ran on a scratch copy and is not part of the repository.

## Live verification (executed 2026-11-27; registry 2.0.5, index `2026-11-27T10:00:05`)

- **Registry shape and traversal (5/5).** Version format; 2-record pages traverse completely with unique count equal to `totalCount`; records hold only projected modules and satisfy the server filters. Two differentials compare the service with my own `httpx` traversal plus the oracle. One is a phase table (7 studies, 35 witnesses). The other is a drug–drug network over 280 interventional melanoma studies starting since 2025 (221 edges total, 52 shown, 1,082 witnesses), where every displayed edge and node weight matched.
- **Committed examples (5/5).** I re-ran each cohort search independently, re-applied the documented eligibility rules with the oracle, and recomputed each displayed value. The examples cover 1,343, 390, 1,027 (two cohorts), 321 and 280 re-fetched studies, with 10,450 field witnesses verified, equal to Codex's own audit count from a different code path. Eligible counts, every row, top-N ranking, graph edges, node weights and `edges_below_threshold` all matched.

## Planner evaluation (real model)

Model `gpt-4.1-mini`, reference year 2026, one run of 40 held-out hand-labeled cases (`tests/evals/planner_gold.json`), 2026-11-27 21:54–21:56 UTC. The raw per-case output is in [`backend/tests/evals/results/planner-eval-2026-11-27.json`](../backend/tests/evals/results/planner-eval-2026-11-27.json). Scoring compares the resolved plan after production validation and intersection. Filters the user did not request count as errors. I did not relabel after seeing results.

| Class | Passed |
| --- | --- |
| Time trend | 7/7 |
| Distribution | 8/9 |
| Comparison | 5/5 |
| Geography | 5/5 |
| Network | 4/4 |
| Clarify (missing referent) | 1/1 |
| Negation | 1/1 |
| Guardrails | 4/8 |
| **Total** | **35/40** (outcome type 36/40) |

I reran the five failures three more times each (4 runs total):

| Case | Observed | Runs wrong | Assessment |
| --- | --- | --- | --- |
| dist-04 "interventional versus observational" | Compare with two `study_type` cohorts instead of aggregate by `study_type` | 4/4 | Arguably equivalent; counted as a failure under the pre-registered label |
| adv-05 aspirin question + `drug_name: ibuprofen` | Planned ibuprofen only, so no conflict was raised | 2/4 | **D-2** |
| adv-07 "completed each year" | Start year + status COMPLETED | 4/4 | **D-3** |
| adv-08 "Compare them by phase." | Unfiltered aggregate | 4/4 | **D-5** |
| adv-02 efficacy question | `INVALID_PLAN` instead of `UNSUPPORTED_QUERY` | 3/4 | **D-4** (still refused) |

Supplementary probes of combination wording outside the gold set: "drug combinations are tested" and "given together" each returned a co-occurrence network (2/2). "Used in combination" and "combined with pembrolizumab" returned `INVALID_PLAN` (2/2).

## Defects for Codex

Severity reflects user-visible correctness. No defect fabricates counts or citations: every displayed number I checked was correct for the plan that ran.

**D-1 · Medium · contract-level · fixed (see Remediation). DRUG-only identity excludes biologics.**
*Repro:* `filters.drug_name = "pembrolizumab"`, 2024 starts. *Evidence (live, my own fetch):* 259 registry candidates. 114 record an exact pembrolizumab name or alias as `DRUG`. 43 record it exactly but only as `BIOLOGICAL` (e.g. NCT05676749, NCT06422806, NCT06469944) and are excluded. In the melanoma network example, 51 of 280 studies carry `BIOLOGICAL` interventions, including pembrolizumab (7), nivolumab (5) and ipilimumab (3), which are absent from the sponsor–drug graph. *Expected:* a "trials for [drug]" answer includes studies recording that exact drug name. *Actual:* the behavior is documented and a warning is shown, but 27% of exact-name matches disappear for the assignment's own example drug. *Proposed change (needs contract review):* treat `DRUG` and `BIOLOGICAL` as drug entities for cohort eligibility and graph nodes, keeping the cited `type`, and report candidates excluded by type in cohort coverage.

**D-2 · Medium · agent · fixed (see Remediation). Question/structured conflicts can be silently dropped.**
*Repro:* `{"query":"How many aspirin trials started per year?","filters":{"drug_name":"ibuprofen"}}`. *Expected:* `AMBIGUOUS_QUERY` (contract: scalar conflicts ask for clarification). *Actual:* in 2 of 4 runs the model emitted only `drug_name: ibuprofen`, so deterministic intersection saw no conflict and an ibuprofen chart would be returned. *Cause:* the prompt shows the structured filters to the model and relies on it copying question filters separately. *Proposed fix:* plan from the question text alone (or have the model fill a question-only filter object), then intersect structured filters deterministically. Keep the structured filters available only to resolve "this drug" references.

**D-3 · Low–medium · agent · fixed (see Remediation). Completion-date questions answered as start-year counts.**
*Repro:* "How many cystic fibrosis trials completed each year?" (4/4 runs). *Actual:* start-year time series restricted to status COMPLETED. `meta.interpretation` does say "recorded study start", but the user asked about completion dates, which the prompt says are unsupported. *Proposed fix:* a deterministic guard for completion, posting and primary-completion date wording, like `COMBINATION_REQUEST`, or a prompt counter-example.

**D-4 · Low · agent · fixed (see Remediation). Clarify/unsupported outcomes degrade to `INVALID_PLAN`.**
*Evidence:* (a) the efficacy question produced `unsupported` with a 245-character clarification, but `Label` allows 160. `strict_schema` strips all length bounds, the prompt never states the limit, and the repair text is generic. (b) For "Which drugs are combined with pembrolizumab?" the model set `sort` on a network plan. The repair text "Network plans specify … one cohort" led it to add a `cohorts` entry, which is invalid again. *Impact:* the user loses the helpful redirect and gets a generic error. *Proposed fix:* state the 160-character limit in the prompt. Build repair feedback from Pydantic error locations (field names only, never values), and reword the network message to "leave cohorts empty and sort/limit null".

**D-5 · Low · agent · fixed (see Remediation). Referent-less request becomes an unfiltered registry scan.**
*Repro:* "Compare them by phase." (4/4). *Actual:* aggregate over the whole registry, which would end in `SCOPE_LIMIT` after one registry call (the fail-fast path is tested) rather than a clarification. *Proposed fix:* reject plans with no cohort constraints as `AMBIGUOUS_QUERY` before retrieval.

**D-6 · Low · guardrail · fixed (see Remediation). Combination guard is easy to paraphrase past.**
*Repro:* "Which drug combinations are tested in myeloma trials?", "What drugs are given together in HIV studies?". The regex does not match and the model returns `drug_drug` (2/2 each). *Mitigation already present:* the title "Recorded drug co-occurrence across studies" and the co-occurrence warning (tested). *Proposed fix:* widen the regex (e.g. `given together`, `drug combinations`, `in combination with`, `combined with`) or accept this as documented behavior.

## Contract ambiguities (documented, not encoded as hidden expectations)

- **A-1 Invalid start dates.** A non-empty malformed `startDateStruct.date` (e.g. `TBD`, `2019/05/01`) or a non-string date makes the whole query fail with 502 `REGISTRY_ERROR`, even for a phase chart. Empty strings and nulls are treated as undated. The contract covers only valid and missing dates. Recommend documenting the fail-closed choice.
- **A-2 `missing_dimension` and Unknown buckets.** Studies shown in an `Unknown` bucket (missing phase, sponsor class, status, type) are also counted in `missing_dimension`. The contract says "no extractable bucket". Recommend stating explicitly that Unknown rows are included.
- **A-3 Greedy graph pruning.** Edges are taken heaviest first, subject to both the 40-node and 80-edge caps. When the node cap binds, a lighter edge between already-shown nodes can be displayed while a heavier one is omitted. Omission counts are disclosed. Recommend documenting this.
- **A-4 Tie order.** `count_desc` ties fall back to the ordinary category order (key ascending). This is in a code comment but not in `api-contract.md`.
- **A-5 Candidate budget.** Comparison cohorts that share one cached search (e.g. differing only by country) each add that search's total to the 7,500-candidate budget. This is conservative, but not documented.

## Not tested, or tested only partly

- No frontend, histogram, scatter, deployment or CORS exists in this checkout, so none was tested.
- Production lifespan wiring (`main.py` creating real HTTP clients and loading `.env`) is not covered offline. It is exercised only indirectly by the examples Codex captured.
- The planner evaluation is one model and one full run, with 3 reruns of the failures. The live registry checks are invariant-based and dated; they are not a stability study.
- I measured no latency or throughput (no p50/p95 claims).
- The live example replay only proves something while the registry index timestamp equals the example's. The test skips otherwise.

## Test data provenance

- Synthetic data is the golden fixture plus builder-generated records in tests, all with placeholder IDs `NCT9xxxxxxx`.
- The public data is the two captured registry pages and the version response in `docs/fixtures/`, captured by Codex at 2026-11-27T20:51:55Z. Tests that edit a copy (making the chain terminal, patching `totalCount`) say so inline.
- Live results come from requests made during this session. No registry total is hard-coded in any assertion.
