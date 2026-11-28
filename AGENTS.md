# Shared repository instructions

Read `ASSIGNMENT.md` first, then `IMPLEMENTATION_PLAN.md`. The original assignment wins over this proposed plan. Read `AGENT_PROMPTS.md` for role-specific handoffs. The candidate owns final architecture decisions and submission.

## Non-negotiable invariants

- ClinicalTrials.gov is the authoritative source. LLMs interpret questions into validated, typed plans; they never fabricate counts, citations, API expressions, or executable code.
- Deterministic analytics operate on normalized records, deduplicating by NCT ID. Count distinct studies per bucket; document overlap, missing fields, date type, search semantics, cohort membership, and geographic/network interpretation.
- Fetch all pages or fail explicitly; no silent truncation, fake zeroes, invented data, or claims of completeness. Treat registry and user strings as untrusted. Bound runtime, response size and graph complexity.
- Every displayed datum has exact raw field/value evidence and the contributing NCT IDs. For counts, distinct citation IDs equal the numeric count/weight. Preserve full evidence or refuse scope; no invented excerpts.
- All public APIs are typed and versioned; validate requests, plans and responses. Frontend renders specs only, never computes analytical values. Keep docs and generated types synchronized.
- Production code: clean interfaces, small meaningful components, type annotations, docstrings and comments explaining non-obvious decisions/invariants. Avoid redundant comments, dead code, giant modules, speculative infrastructure and secrets.

## Ownership and workflow

- Codex owns production implementation and architecture docs; Claude independently owns test design, test code and validation report; use separate branches/worktrees if concurrent. UI agent owns UI and DESIGN.md; no backend changes without coordination.
- Freeze request/plan/response contracts early. Record any changes and notify other agents. Keep changes focused. Test before declaring done. Claude must not derive expected counts by copying production algorithms or weaken tests to pass; Codex fixes production defects.
- Update handoff with commit, files, commands and actual results, failures/skips, assumptions, next step. Do not claim live calls, test passes, coverage, or deployment without evidence. Report blockers plainly.
- Never include real keys, `.env`, node_modules, virtualenv, caches or fabricated example runs in submission. Final examples must be actual outputs from the running system. Synthetic fixtures must be labeled.
- Prioritize system design, agent correctness, code quality, five core query classes, provenance and documentation. UI is bonus; cut optional features before core correctness. Follow Impeccable local skill for design work.

## Definition of done

Clean checkout runs with documented commands; offline tests, lint, types and UI build pass or known failures explicitly listed; real examples captured if live credentials available; source evidence verified; README includes AI disclosure, design reasoning, tradeoffs, limitations, schema and test results; archive inspected. No manufactured claims. Candidate reviews final work and can explain decisions.
