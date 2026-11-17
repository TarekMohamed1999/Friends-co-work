# Handoff: Friends Co-worker

Where the project stands between sprints. Rewrite this file (do not append) at the end of every sprint and whenever work stops mid-sprint. Decisions go in [memory.md](memory.md), not here.

**Last updated:** 2026-11-17 · **Phase:** Sprint 2, end of day 3 · **Code:** `backend/` 203 tests, `frontend/` 53 tests, served at http://localhost:8200 (restarted on the day-3 code; no new migration).

## Where we are

- **Sprint 2 documents are approved** (M-54). Decisions M-19 to M-54 are in `memory.md`; build notes and staging results are in [doc 05 §16](docs/05-technical-design-sprint-2.md).
- **Day 3 is done (code, committed):**
  - **Versions and chat:** a correction in the chat makes a new output version (the old one stays readable, its open proposals are withdrawn, the correction is kept as feedback); the owner can also edit a result. Chat and version selector are on the agent page. Only agents with `can_correct` take chat corrections (the test agent); T1, T2 and T3 are edited instead.
  - **Package approval:** proposals run in order with `$ref` between them, stop at the first failure, and can be retried.
  - **T3 (`tender.item_summariser`):** the model writes titles, code checks them (numbers, 120 characters, boilerplate), retries once, blocks what still fails, asks when an existing template is nearly identical. Live: $0.001 to $0.002 for 3 lines.
  - **Push approved templates:** confirmation dialog, then templates are created in the ERP at rate 0 (name-only drafts until T2 supplies breakdowns); blockers stop the push; repeating it creates nothing twice. Checked live on `site1.local` (3 templates pushed, then deleted with their `WI-` Items).
  - **T2 (`tender.breakdown_engineer`), matching only:** matches lines to templates by code and asks when two templates fit; lines with no template are listed for T3.
- **Not done:** T2's breakdown suggestion; "Add all to Tender" and S13; T6; T5; the BOQ review screen; T1's PDF/scan path and the model comparison; the **browser check** of the question card, chat and Push dialogs (Claude's browser cannot reach this VM; component tests and live API calls were used). Tarek can try it at http://192.168.1.95:8200 (agent Tender → BOQ item summariser; enabled on the dev database with the dev model, and `cw-test@friends.test` has its grants; the breakdown engineer must first be enabled in Admin → Agents and granted).
- **Dev data:** agents `tender.boq_parser` and `tender.item_summariser` are enabled on the dev database with model `deepseek/deepseek-v4.1-flash-1017`; `tender.breakdown_engineer` is created disabled (it uses no model). `cw-test@friends.test` has the Tender Engineer Civil ERP role; its password is only in an earlier session scratchpad.

## Next steps

1. **Day 4 (plan first, M-11):** T2's breakdown suggestion and T3 as its title helper (M-34, M-35, M-37, M-38, M-40); T5 read-and-show; child runs (C25); the BOQ review screen with per-line approval, the breakdown editor with the ERP item picker, and **Add all to Tender** with **S13**.
2. **Day 5:** T6 pipeline and chat (chat last, M-53); T1's PDF text layer, scans and the vision-model comparison (S16, S17); golden-set run and report; Arabic and phone smoke; user guide.
3. **Tarek:** send golden-set BOQs with the engineer-approved result (including text PDFs and scans); try the Push dialogs, chat and question card in a browser.
4. **ERP team:** decide whether Tender roles get read access to UOM, and build `update_tender_resource_rates` ([spec](docs/erp/01-update-tender-resource-rates.md)).
5. **Still open from Sprint 1:** Tarek's click-through and a Docker machine (Q1).

## Open questions

| Doc | Q | Topic | Needed by |
| --- | --- | --- | --- |
| 02 | Q25 | Acceptable cost per BOQ line and per BOQ | After the first full run |
| 02 | Q20 | More golden-set BOQs (incl. PDF and scans) | Ongoing; needed by day 5 |
| — | — | Tender roles: read access to UOM (ERP) | Before T4 pushes templates |
| 01 | Q1 | Docker test machine | Before go-live |
| 01 | Q5 | Start date and working days | Confirm |
| 02 | Q12, Q13 | Department lesson checks; lesson scope | Before the memory sprint (Sprint 3) |

## Risks to watch now

- **Sprint 2 is too big for one week.** Cut line (doc 05 §14): Tender chat, single-proposal edit, T2's model-knowledge breakdown, T5 similar-item suggestions, internet search and price lists, phone polish. Not dropped: versions, T1, T3 and the push actions, T2 matching, the golden-set report.
- **T5 cannot write prices until the new ERP method exists.**
- **Golden set is thin:** one sample BOQ, and its only "expected" file is the parser's own result. T3 has no golden pairs yet (BOQ text and engineer title); only its hard checks are tested.
- **T2's ask-when-two-fit rule** (a different template within 0.15 of the best score) is untuned and may ask too often on real BOQs; it is capped at 10 questions per run.
- **`runs.state` size with scans (S17)** is unmeasured. Model runs of agents with `can_correct` now keep their input list after finishing (purged with the other payloads).
- **Templates are unmarked and unpriced** (M-29, M-32): the review before Push is the only check.
- **Not yet clicked through:** Sprint 1 pages and the day-2/3 pages in a browser; the Docker package is untested.
- Notes: `cw.sh stop` also kills anything on :8200 and arq workers; tests never read the dev OpenRouter key; creating an ERP template also creates an Item `WI-<name>`; a push of a template with a breakdown needs existing ERP Item codes (the ERP refuses unknown ones).
