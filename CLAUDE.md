# Friends Co-worker

Internal AI workplace for Friends Construction and Development: department tabs with AI agents, integrated with ERPNext, with human approval of every ERP change. See [README.md](README.md).

## Start of every session

1. Read [handoff.md](handoff.md): where the project stands and what comes next.
2. Read [memory.md](memory.md): decisions Tarek has made. Do not reopen them unless Tarek asks.

## Plan before building

- "Start sprint Y, day M" (or stage X) means **plan that day first** in plan mode and wait for Tarek's approval. No large implementation without an approved plan. Bug fixes and small edits do not need one (M-11).

## Guiding documents

- **[docs/02-brd-prd.md](docs/02-brd-prd.md) is the roadmap.** Scope, priorities, releases and open questions come from it. Work not in the PRD is added there first, with a version bump and a "Changes in x.y" note at the top.
- **Each sprint's technical design** (`docs/NN-technical-design-sprint-N.md`) says how that sprint is built. Build from it; when the build has to differ, update the design first.
- Each sprint also has a problem definition; agent specs live in `docs/agents/`, one per agent.

## Docs move with the code (M-71)

- **Every change updates the docs in the same piece of work**, not later: the sprint technical design's body sections (architecture, data model, components, API, security, tests, risks), not only dated build notes; the BRD/PRD (version, "Changes in x.y", FR, traceability, release plan); the agent spec; the user guide (en and ar); README table if a doc is added; handoff.md.

## Keeping memory.md and handoff.md current

- **memory.md:** when Tarek makes a decision, append an entry (next M-number, date, decision, why, where it is recorded). It is append-only: mark replaced entries **Superseded** and add a new one. Claude's own proposals are not decisions; they stay as PRD open questions until Tarek confirms.
- **handoff.md:** rewrite it at the end of each sprint and whenever work stops mid-sprint: current state, next steps, blocking questions, risks.
- Update the README's document table when a document is added.
