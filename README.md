# Friends Co-worker

Internal AI workplace for Friends Construction and Development. Each department has its own AI agents and orchestrator. The app is fully integrated with ERPNext, and a human approves every change before it reaches the ERP.

Status: **Sprint 1 built** (platform skeleton: sign-in with ERP, departments, agent runs, approvals, budgets, audit, health). Waiting for Tarek's click-through and a Docker host for the production package. See [handoff.md](handoff.md).

## Documents

| # | Document | Scope |
| --- | --- | --- |
| 01 | [Problem Definition: Sprint 1](docs/01-problem-definition-sprint-1.md) | Platform skeleton |
| 02 | [BRD & PRD](docs/02-brd-prd.md) | Whole platform, Sprints 1–4 and later |
| 03 | [Technical Design: Sprint 1](docs/03-technical-design-sprint-1.md) | Architecture, block diagram, build plan, build notes |
| 04 | [Problem Definition: Sprint 2](docs/04-problem-definition-sprint-2.md) | Tender agents |
| 05 | [Technical Design: Sprint 2](docs/05-technical-design-sprint-2.md) | Pause and resume, versions, child runs, package approval, Tender agents |
| 06 | [User guide: Tender tab](docs/06-user-guide-tender.md) · [Arabic](docs/06-user-guide-tender.ar.md) | How a Tender engineer uses BOQ to Tender and the single agents |
| — | [ERP method spec](docs/erp/01-update-tender-resource-rates.md) | New contracting API method for the pricing agent, for the ERP developer |
| — | [ERP method spec: contract rates](docs/erp/02-get-subcontract-rates.md) | Withdrawn (M-58): contract prices are read by the pricing agent's service account instead |
| — | [Agent specs](docs/agents/) | One per agent: T1 [parser](docs/agents/tender-boq-parser.md), T2 [breakdown](docs/agents/tender-breakdown-engineer.md), T3 [summariser](docs/agents/tender-item-summariser.md), T4 [pusher](docs/agents/tender-template-pusher.md), T5 [pricing](docs/agents/tender-pricing.md), [internet price search](docs/agents/tender-price-search.md), T2b [consistency reviewer](docs/agents/tender-breakdown-consistency.md), [librarian](docs/agents/tender-librarian.md), [indexer](docs/agents/tender-indexer.md), T6 [orchestrator](docs/agents/tender-orchestrator.md) |
| — | [Install guide](deploy/INSTALL.md) | Production install with Docker Compose |

The **BRD & PRD is the roadmap**; each sprint's **technical design** says how it is built.

| File | Purpose |
| --- | --- |
| [memory.md](memory.md) | Decisions made while building the project (append-only) |
| [handoff.md](handoff.md) | Where we are between sprints and what comes next |
| [CLAUDE.md](CLAUDE.md) | Working rules for Claude in this repository |

## Environments

- **Dev/test:** the ERPNext dev VM (no sudo, no Docker), run natively with `cw.sh`.
- **Production:** a separate server, using the Docker Compose package in `deploy/`.
