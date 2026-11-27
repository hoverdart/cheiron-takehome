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

- **One provider and one repair.** A second model call can repair a malformed plan. Registry strings remain outside the prompt. Filter conflicts ask for clarification before retrieval. The provider exposes no tools.
- **Registry search before local eligibility.** Quoted phrases discover candidates. Typed date and study-type parameters help constrain retrieval. Local eligibility checks apply exact record predicates and preserve their source evidence.
- **Full pagination and projected evidence.** Select the fields needed for analytics and retain exact values from that response. Keep citations inline for portability and apply an explicit size budget.
- **Shared counting.** Dimensions supply evidence-backed buckets. A single accumulator counts distinct IDs per bucket and handles comparison cohorts. Graphs accumulate distinct IDs per node and relationship.
- **Versioned contract.** The HTTP payload and internal plan schema are generated from explicit types. Inject the planner and registry for offline validation. A frontend can render the spec directly.
- **Implementation departures.** Use one strict provider-compatible plan envelope with semantic operation validation and one group dimension. Use a projection verified against metadata and sample records. API-generated docs provide a runnable interface for the backend assignment.
