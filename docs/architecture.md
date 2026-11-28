# Architecture

The service uses a constrained planner and a deterministic registry pipeline. The planner selects an operation, dimension, and typed filters. All values in a visualization come from returned records and explicit counting rules.

```mermaid
flowchart LR
    A[Validated question] --> B[Structured OpenAI plan]
    B --> C[Semantic validation]
    C --> D[Allowlisted search compiler]
    D --> E[Bounded registry pagination]
    E --> F[Normalized studies and raw evidence]
    F --> G[Aggregation or network analysis]
    G --> H[Validated visualization and citations]
```

- **One provider and one repair.** A second model call can repair a malformed plan, with feedback that names the failing fields but never repeats candidate text. Registry strings and structured filter values remain outside the prompt; the model sees only which structured fields were supplied. Filter conflicts, unscoped plans, non-start date bases and combination wording are refused deterministically before retrieval. The provider exposes no tools.
- **Registry search before local eligibility.** Quoted phrases discover candidates. Typed date and study-type parameters help constrain retrieval. Local eligibility checks apply exact record predicates and preserve their source evidence.
- **Full pagination and projected evidence.** Select the fields needed for analytics and retain exact values from that response. Keep citations inline for portability and apply an explicit size budget.
- **Shared counting.** Dimensions supply evidence-backed buckets. A single accumulator counts distinct IDs per bucket and handles comparison cohorts. Graphs accumulate distinct IDs per node and relationship.
- **Versioned contract.** The HTTP payload and internal plan schema are generated from explicit types. Inject the planner and registry for offline validation. A frontend can render the spec directly.
- **Implementation departures.** Use one strict provider-compatible plan envelope with semantic operation validation and one group dimension. Use a projection verified against metadata and sample records. API-generated docs provide a runnable interface for the backend assignment.

## Operational limits

The service shares separate async HTTP pools for model and registry traffic. Clients use fixed HTTPS hosts, reject redirects and bound response bodies. Registry pagination uses the initial `totalCount` and cursor chain, then verifies the unique count. The query service checks the registry index before and after all cohort retrievals. A request-local cache avoids repeating identical searches in a comparison. Registry 429 and 5xx responses and transport errors can retry twice. Valid `Retry-After` values take precedence over jittered backoff and remain subject to the query deadline. Registry requests start at least 500 ms apart per process, with a longer backoff for HTTP 429. Model request failures return an explicit error. A disconnected caller cancels outstanding async work.

| Resource | Default budget |
| --- | --- |
| Query body | 64 KiB, 5 seconds to read |
| Execution | 60 seconds, 4 concurrent queries per server process |
| Planner | 2,048 output tokens per call, 128 KiB response, at most two calls |
| Registry per cohort | 500 records per page, 50 pages, 5,000 unique studies, 4 MiB per page, 12 MiB total |
| Registry across cohorts | 7,500 candidate studies summed over up to three cohorts; cohorts sharing one cached search each count its total |
| Computation | 100,000 study-to-bucket memberships and 2,000 displayed table rows |
| Network | 24 distinct drugs per study, 40 displayed nodes, 80 displayed edges |
| Output | 6 MiB for serialized citations, 8 MiB for the complete response |

Oversized analytical scopes raise `SCOPE_LIMIT`. Run with one server process for local evaluation. A public deployment would need authentication, rate limits and service monitoring around the paid planner endpoint.

## Extending the engine

A new categorical dimension needs a typed dimension name, a source-verified field projection, an evidence-bearing extractor and a missing-value rule. The counting engine, citation format and HTTP route can stay the same. Export the schema and update the planner catalog and consumers together.
