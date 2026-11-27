# TrialScope frontend handoff

## Scope

The UI is on `ui/trialscope`, branched from `58c5e49` in a separate worktree from independent backend QA. It uses the published v1 schema for generated TypeScript and runtime validation. The five preset responses are the audited registry captures in `examples/`. The initial result is a labeled recording. Running a question live is a separate action. The UI retains drafts and distinguishes pending, canceled, failed, empty, live, and recorded results.

React renders counts, network relationships, coverage, and source fields supplied by the API. The chart adapters map values into visual channels, use the server order and preserve the individual datum IDs. The Data view provides the same source actions without using the visualization. Downloads contain the original response text. See [the design system](DESIGN.md).

## Verification

| Check | Observed result |
| --- | --- |
| `npm run generate`, `npm run lint`, `npm run typecheck`, `npm run build` | Passed on Node 24.18.0. |
| `npm test` | Six tests passed for contract validation, rendering inputs, and exact evidence references. |
| `PLAYWRIGHT_CHANNEL=chrome TRIALS_LIVE=1 npm run test:browser` | Eight tests passed in 32.5 seconds. Covered all recorded variants, direct chart marks, graph nodes and edges, exact download, scope and clarification, empty results, cancellation and stale responses, responsive rendering and five live preset responses. |
| axe in Chrome | Zero detected WCAG A/AA violations in the three viewport snapshots and the open mobile evidence drawer. |
| Visual review | Inspected captures at 1440, 768 and 375 px, including the desktop and mobile network and mobile evidence drawer. |

Live browser requests used the running backend from the independent QA checkout with the frozen v1 contract. The UI branch contains no backend or schema changes. The browser used emulated sizes in Chrome. Screen-reader software and physical devices were outside these checks.

## Impeccable review and polish

Impeccable 4.8.2 was used for direction, craft review, detector evidence, and a fresh finish review. Independent design and detector assessments were isolated. The initial design review scored 28/40. The reviewer cleared the revised captures for release after date caveats moved beside the plot, coverage clarified retrieval completeness, zero-length bars stayed at baseline, network labels and Data guidance improved, and the mobile preset list shortened. Recorded results retain their saved scope when a draft contains live filters.

The source detector reported zero findings. The Chrome overlay flagged the bordered Chart/Data switch inside the result surface and compact SVG graph labels. The switch groups two mutually exclusive views. Long labels can truncate or be suppressed to avoid collisions. Full names and evidence are available in Data. At 375 px, short screens may need to scroll to the first plotted mark. The browser host was unavailable to the reviewers, so the detector used a fresh Chrome/Playwright session and the design reviewer checked six captures and source. Detector servers were stopped after review.

Local captures are in `.impeccable/review/`. Run `npm run test:browser` to recreate the viewport captures in Playwright test output.

## Clean checkout

A fresh clone of `54d6f14` ran `npm ci`, regenerated identical OpenAPI types, and passed lint, the six unit tests, typecheck and production build. Chrome opened the compiled recording, Data view and source drawer from a Vite preview, with zero page errors. The temporary preview was stopped. The macOS install emitted a nonblocking npm notice about the optional `fsevents` script. The existing local dev preview remains available for inspection.
