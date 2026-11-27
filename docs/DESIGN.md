---
name: TrialScope
description: Clinical trial exploration with inspectable source evidence
colors:
  paper: "#f7f8f5"
  surface: "#ffffff"
  scope: "#f0f3f8"
  ink: "#19253d"
  secondary: "#516079"
  rule: "#dbe1e9"
  cobalt: "#2844b9"
  cobalt-tint: "#eef2ff"
  teal: "#086d62"
  plum: "#7d4384"
  error: "#962d38"
typography:
  display:
    fontFamily: Instrument Serif
    fontSize: 4.25rem
    fontWeight: 400
    letterSpacing: -0.027em
  body:
    fontFamily: DM Sans Variable
    fontSize: 1rem
    fontWeight: 400
rounded:
  surface: 12px
  action: 7px
spacing:
  target: 44px
components:
  button-primary:
    backgroundColor: "{colors.cobalt}"
    textColor: "{colors.surface}"
    rounded: "{rounded.action}"
---

# TrialScope design

The researcher can ask a question, check what the service counted, and trace a plotted value to the source studies. The evaluator can open a recorded response immediately and submit any example live. The editor, graph or chart, and evidence share one page.

## Art direction

An editorial scientific report with a working query editor. Warm near-white paper and fine blue-gray rules delineate regions. Ink carries reading text; cobalt carries actions and the first data series. The chart is the central visual; typography and space carry the rest of the composition. Instrument Serif headlines, DM Sans controls and body, and a system monospace for IDs and raw JSON. Self-host the display and body fonts so the local demo does not depend on an external font service.

| Token | Value | Role |
| --- | --- | --- |
| Paper | `#f7f8f5` | Workspace |
| Surface | `#ffffff` | Query and chart surfaces |
| Ink | `#19253d` | Headings and data |
| Secondary | `#516079` | Context and captions |
| Rule | `#dbe1e9` | Neutral separators |
| Cobalt | `#2844b9` | Primary action, chart series, focus |
| Indigo tint | `#eef2ff` | Selected controls |
| Teal | `#086d62` | Second series and drug nodes |
| Plum | `#7d4384` | Third series |
| Error | `#962d38` | Validation and upstream failures |

Use 4, 8, 12, 16, 24, 32, 48 and 64 px spacing steps, 12 px surface radii, and 44 px minimum target height. Separate rows with rules. Reserve a shadow for the overlaid evidence drawer. The drawer uses a short reveal and respects reduced motion.

## Layout and behavior

- At 1440 px the question area fills the main grid, with the result chart beside a narrow coverage column. At 768 px coverage follows the chart. At 375 px the editor actions wrap, charts narrow and the drawer opens from the bottom. Tables can scroll within their own containers.
- Start with the captured start-year example, visibly labeled as a recorded snapshot. Selecting a preset fills the question and retains draft filters. View recorded result always uses the saved scope. Run live submits the draft filters.
- The current request is identified with each result. Edits and canceled, pending, or failed runs can leave an earlier result available under a previous-result label. Loading is indeterminate. Empty, scope, and clarification messages preserve the editor and describe the next action.
- Use the response encoding, category order and supplied values. Bar chart orientation adapts to dense categorical series. Time-series cohorts use distinct marker shapes. Graph node groups use distinct shapes and colors and a fixed circular layout with overlapping labels suppressed. Date caveats and geographic scope appear beside the relevant plot. Graph edges visualize the supplied weights. Keep counts and scope in the data table and evidence view.
- Every datum has a labeled evidence action. Table and evidence pagination exposes the whole response. The drawer uses native dialog focus containment, Escape, explicit close, and focus restoration. Study links and raw fields are shown exactly and scroll locally when needed. The JSON button downloads the original response text.
