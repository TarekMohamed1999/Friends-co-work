# Friends Co-worker

Internal AI workplace for Friends Construction and Development. Each department has its own AI agents and orchestrator. The app is fully integrated with ERPNext, and a human approves every change before it reaches the ERP.

Status: **Sprint 1 built** (platform skeleton: sign-in with ERP, departments, agent runs, approvals, budgets, audit, health). Waiting for Tarek's click-through and a Docker host for the production package. See [handoff.md](handoff.md).

## Documents

| # | Document | Scope |
| --- | --- | --- |
| 01 | [Problem Definition: Sprint 1](docs/01-problem-definition-sprint-1.md) | Platform skeleton |
| 02 | [BRD & PRD](docs/02-brd-prd.md) | Whole platform, Sprints 1–3 and later |
| 03 | [Technical Design: Sprint 1](docs/03-technical-design-sprint-1.md) | Architecture, block diagram, build plan, build notes |
| — | [Install guide](deploy/INSTALL.md) | Production install with Docker Compose |

Agent specs will live in `docs/agents/`, one per agent.

The **BRD & PRD is the roadmap**; each sprint's **technical design** says how it is built.

| File | Purpose |
| --- | --- |
| [memory.md](memory.md) | Decisions made while building the project (append-only) |
| [handoff.md](handoff.md) | Where we are between sprints and what comes next |
| [CLAUDE.md](CLAUDE.md) | Working rules for Claude in this repository |

## Environments

- **Dev/test:** the ERPNext dev VM (no sudo, no Docker), run natively with `cw.sh`.
- **Production:** a separate server, using the Docker Compose package in `deploy/`.
