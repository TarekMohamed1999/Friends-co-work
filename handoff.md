# Handoff: Friends Co-worker

Where the project stands between sprints. Rewrite this file (do not append) at the end of every sprint and whenever work stops mid-sprint. Decisions go in [memory.md](memory.md), not here.

**Last updated:** 2026-11-17 · **Phase:** Sprint 2, end of day 1 (definition day, documents only; no code changed) · **Code:** Sprint 1 as committed (`backend/` 135 tests, `frontend/` 35 tests), served at http://localhost:8200.

## Where we are

- Sprint 1 is built and committed (six commits on `master`). Tarek's browser click-through and the Docker package test (Q1) are still open (next step 4).
- **Sprint 2 day 1 (done):** decisions M-19 (all six Tender agents in Sprint 2), M-20 (memory is its own sprint after Sprint 2), M-21 (Tarek supplies the golden set during the sprint). BRD is **v1.9**. New documents, all **draft, awaiting Tarek's approval**:
  - [04 Problem Definition, Sprint 2](docs/04-problem-definition-sprint-2.md)
  - [05 Technical Design, Sprint 2](docs/05-technical-design-sprint-2.md) (decisions D17–D25, staging checks S11–S17, day-by-day plan with a cut line)
  - [Agent specs T1–T6](docs/agents/): T1 is complete; T2–T6 follow the same template; T5 is blocked on Q18/Q19 and T4's marking of AI-created templates on Q17.
- **Key finding:** `~/contracting-hub` already holds about 3,800 lines of working prototype code for the same path (BOQ Excel parser, template matching with a model vote, template-title rules, item mapper) plus a real sample BOQ and a saved model run in `samples/`. The design proposes porting it with tests (D17, Q24).
- Another finding: a Tender line needs an existing template (`add_boq_lines` skips lines whose template is missing), so the order is fixed: parse, match or create templates, then add lines.

## Next steps

1. **Tarek:** review docs 04 and 05 and the six agent specs; approve or comment.
2. **Tarek, before day 2:** answer **Q24** (reuse the hub's code) and **Q21** (model choice and zero retention for BOQ reading). Before day 3: **Q17** (marking AI-created templates), **Q18** (where prices land), **Q19** (pricing rules). Send golden-set BOQs with the engineer-approved result as they are ready.
3. **Day 2 (plan first, M-11; the design is the plan once approved):** first hour S11, S12, S15 (SDK stop and resume, Tender-only ERP user, parser port reproduces the hub's result); then migration 0003, the engine split with pause and resume, the answer API and question card, the parser port, T1 and the golden-set runner.
4. **Still open from Sprint 1:** Tarek's click-through (approvals, health, usage, audit, Arabic and phone) and a Docker machine (Q1) to test `deploy/INSTALL.md`.

## Open questions

| Doc | Q | Topic | Needed by |
| --- | --- | --- | --- |
| 01 | Q1 | Docker test machine (verifies the production package) | Before go-live |
| 01 | Q5 | Start date and working days | Confirm |
| 02 | Q17 | Marking AI-created templates (needs an ERP change) | Sprint 2 day 3 |
| 02 | Q18, Q19 | Where prices land; pricing rules | Sprint 2 day 3 |
| 02 | Q21 | Zero retention and model choice per agent | Sprint 2 day 2 |
| 02 | Q24, Q25 | Reuse the hub's code; acceptable cost per BOQ line | Day 2; after the first full run |
| 02 | Q12, Q13 | Department lesson checks; lesson scope | Before the memory sprint (Sprint 3) |
| 02 | Q20 | More golden-set BOQs | Ongoing, first extra by day 3 |

Answered this session: Q11, Q16, Q20 (M-19..M-21).

## Risks to watch now

- **Sprint 2 is too big for one week** (six agents plus pause and resume, versions, child runs, package approval, review screen). Recorded in doc 04 §9; doc 05 §14 has the cut line and the things that must not be dropped.
- **SDK stop and resume** (D18) is an assumption until S11 passes; the fallback is named in doc 05.
- **Golden set is thin** (one sample BOQ today); accuracy numbers must always state the sample size.
- **Not yet clicked through (Sprint 1):** approvals, usage, audit and the health page are covered by tests only; the first real approval against the ERP has not been run live.
- **Docker package untested:** written from the design, linted as YAML only.
- **`base_modified` format:** `add_boq_lines` takes `modified` only optionally, so the risk is lower for T4; any update agent must still match the ERP's `modified` string.
- **Budget timing, provider stalls, scans and Excel with a real model, RTL with shadcn/ui, ZDR list not a full filter:** unchanged from Sprint 1; see git history of this file.
- Dev data and notes: connection "OpenRouter" (key in untracked `.env`); `platform.document_check` enabled; `cw-test@friends.test` password is only in an old session scratchpad; `cw.sh stop` also kills anything on :8200 and arq workers. Tests never read the dev OpenRouter key.
