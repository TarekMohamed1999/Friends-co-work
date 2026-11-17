# Handoff: Friends Co-worker

Where the project stands between sprints. Rewrite this file (do not append) at the end of every sprint and whenever work stops mid-sprint. Decisions go in [memory.md](memory.md), not here.

**Last updated:** 2026-11-17 · **Phase:** Sprint 2, end of day 1 (definition day; documents and decisions only, no code changed) · **Code:** Sprint 1 as committed (`backend/` 135 tests, `frontend/` 35 tests), served at http://localhost:8200.

## Where we are

- Sprint 1 is built and committed. Tarek's browser click-through and the Docker package test (Q1) are still open (step 4 below).
- **Sprint 2 day 1 is done.** Documents, all **drafts awaiting Tarek's approval**: [04 problem definition](docs/04-problem-definition-sprint-2.md), [05 technical design](docs/05-technical-design-sprint-2.md) (see its "Changes after review" note), [agent specs T1–T6](docs/agents/), [ERP method spec](docs/erp/01-update-tender-resource-rates.md). BRD is **v1.10**.
- **The six agent specs were reviewed with Tarek one by one.** Decisions M-19 to M-53 are in `memory.md`. In short:
  - **T1 parser:** sub-items are separate lines with `parent_text`; one question per unmatched unit; ignore and warn on price columns (client BOQs have no rates); PDF and scans in scope, uncertain quantities flagged.
  - **T2 breakdown:** asks when several templates fit; may suggest from model knowledge, including tools and equipment; small tools and consumables go under materials; the engineer can add, edit and remove breakdown lines.
  - **T3 titles:** the hub's rules; asks on near-duplicates. T2 calls T3 for the title.
  - **T4 pusher is not an agent:** Push and Push approved buttons with a confirmation, and one Add all to Tender button. An item with no ERP match blocks the push until the engineer enters its code on the screen; no agent creates Items; templates stay at rate 0; AI-created templates are not marked.
  - **T5 pricing:** sources are invoices, orders, quotations (company-wide) plus contracts as a reference; 2-month limit; old prices as reference; default average; today's rate confirmed by the engineer. No recent price: optional internet search and uploaded price lists (Could, cut line). Prices land on the Tender's resource rows through a **new ERP method** (spec written).
  - **T6:** per-line approval with "select all without flags"; the card and review screen first, the **chat last** (first on the cut line).
  - **Models:** strict zero retention kept (free and batch variants excluded); starting models DeepSeek (T1, T2, T6), MiniMax or DeepSeek (T3), paid Nemotron (T5); no `deepseek-v4-pro` for now; confirmed on the golden set.
- **Key facts found:** `~/contracting-hub` holds about 3,800 lines of working prototype code for this path, plus a real sample BOQ and a saved model run. A Tender line needs an existing template, so the order is parse, match or create templates, then add lines.

## Next steps

1. **Tarek:** review docs 04, 05, the six agent specs and the ERP method spec; approve or comment.
2. **Tarek, before day 2:** answer **Q24** (reuse the hub's code as the base for T1–T3; I propose yes). **Q25** (cost per BOQ line) can wait for the first full run. Send golden-set BOQs with the engineer-approved result, including text PDFs and scans.
3. **ERP developer:** build `update_tender_resource_rates` from the spec, or tell me who does. T5 writes nothing to the Tender until it exists.
4. **Day 2 (the approved design is the plan, M-11):** first hour S11, S12, S15 (SDK stop and resume, a Tender-only ERP user, the parser port reproduces the hub's result); then migration 0003, the engine split with pause and resume, the answer API and question card, the parser port, T1 and the golden-set runner, and the model comparison on the golden set.
5. **Still open from Sprint 1:** Tarek's click-through (approvals, health, usage, audit, Arabic and phone) and a Docker machine (Q1).

## Open questions

| Doc | Q | Topic | Needed by |
| --- | --- | --- | --- |
| 02 | Q24 | Reuse the hub's parser, matching and title rules (proposed: yes) | Day 2 |
| 02 | Q25 | Acceptable cost per BOQ line and per BOQ | After the first full run |
| 02 | Q20 | More golden-set BOQs (incl. PDF and scans) | Ongoing; first extra by day 3 |
| 01 | Q1 | Docker test machine (verifies the production package) | Before go-live |
| 01 | Q5 | Start date and working days | Confirm |
| 02 | Q12, Q13 | Department lesson checks; lesson scope | Before the memory sprint (Sprint 3) |
| — | — | Golden-set margin for "several templates fit"; categories list T3 uses | During the build |

Answered this session: Q11, Q16, Q17, Q18 (where prices land), Q19, Q20 (supply), Q21 (rule and starting models).

## Risks to watch now

- **Sprint 2 is too big for one week.** Cut line (doc 05 §14), in order: Tender chat, single-proposal edit, T2's model-knowledge breakdown, T5 similar-item suggestions, internet search and price lists, phone polish of the review screen. Must not be dropped: pause and resume, versions, T1, T3 and the push actions, T2 matching, the golden-set report.
- **T5 cannot write prices until the new ERP method exists.** It shows prices meanwhile.
- **Templates are unmarked and unpriced** (M-29, M-32): the review before Push is the only check, so the review screen must show each template's title, unit, category, description and full breakdown.
- **SDK stop and resume** (D18) is an assumption until S11 passes.
- **Golden set is thin** (one sample BOQ today); every accuracy number must state its sample size.
- **Not yet clicked through (Sprint 1):** approvals, usage, audit and the health page are covered by tests only. The Docker package is untested.
- Notes: connection "OpenRouter" (key in untracked `.env`); `cw.sh stop` also kills anything on :8200 and arq workers; tests never read the dev OpenRouter key.
