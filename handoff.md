# Handoff: Friends Co-worker

Where the project stands between sprints. Rewrite this file (do not append) at the end of every sprint and whenever work stops mid-sprint. Decisions go in [memory.md](memory.md), not here.

**Last updated:** 2026-11-17 · **Phase:** Sprint 2, end of day 2 · **Code:** `backend/` 178 tests, `frontend/` 44 tests, served at http://localhost:8200 (restarted on the day-2 code; migration 0003 applied).

## Where we are

- **Sprint 2 documents are approved** (M-54). Decisions M-19 to M-54 are in `memory.md`; build notes and staging results S11, S12, S15 are in [doc 05 §16](docs/05-technical-design-sprint-2.md).
- **Day 2 is done (code, committed):**
  - **Pause and resume:** an agent can ask the user a question with options; the run waits as `awaiting_input`, resumes after the answer, and fails with a plain message after 24 hours. Question card on the agent page.
  - **T1 BOQ parser** works on Excel, ODS and CSV by code (no model, no cost). It asks which sheet to read when there are several, and one question per unit with no ERP match. Sub-items are separate lines with the parent's text; price columns are ignored and listed. Live check against the real ERP on the real sample workbook: 83 lines (equal to the hub's saved run), 2 questions, 7 s.
  - **Parser port** from contracting-hub (XLSX, XLS, ODS, CSV) with tests; golden-set runner `python -m app.eval`.
- **Not done:** reading PDFs and scans in T1; the model comparison (T1 uses no model on spreadsheets); the **browser check of the question card** (Claude's browser is on a different machine from this VM; component tests and the live API flow were used instead). Tarek can try it at http://192.168.1.95:8200 (agent Tender → BOQ parser, signed in as a user with the grant).
- **Dev data:** agent `tender.boq_parser` is enabled on the dev database with model `deepseek/deepseek-v4.1-flash-1017` (not used for spreadsheets). `cw-test@friends.test` has the Tender Engineer Civil ERP role, a grant on the agent and Tender department membership; its password is only in the session scratchpad.

## Next steps

1. **Day 3 (plan first, M-11):** versions and chat corrections (FR-AGT-12/13, `run_outputs`), T3 (titles, called by T2) and the push actions with confirmation (M-33, M-36), start T2; T1's PDF text-layer and scan path with the DeepSeek comparison.
2. **Tarek:** send golden-set BOQs with the engineer-approved result (including text PDFs and scans); the runner is ready for them. Try the question card in a browser.
3. **ERP team:** decide whether Tender roles get read access to UOM (T1 now derives the unit list from templates), and build `update_tender_resource_rates` ([spec](docs/erp/01-update-tender-resource-rates.md)).
4. **Still open from Sprint 1:** Tarek's click-through and a Docker machine (Q1).

## Open questions

| Doc | Q | Topic | Needed by |
| --- | --- | --- | --- |
| 02 | Q25 | Acceptable cost per BOQ line and per BOQ | After the first full run |
| 02 | Q20 | More golden-set BOQs (incl. PDF and scans) | Ongoing; first extra by day 3 |
| — | — | Tender roles: read access to UOM (ERP) | Before T4 pushes templates |
| 01 | Q1 | Docker test machine | Before go-live |
| 01 | Q5 | Start date and working days | Confirm |
| 02 | Q12, Q13 | Department lesson checks; lesson scope | Before the memory sprint (Sprint 3) |

## Risks to watch now

- **Sprint 2 is too big for one week.** Cut line (doc 05 §14): Tender chat, single-proposal edit, T2's model-knowledge breakdown, T5 similar-item suggestions, internet search and price lists, phone polish. Not dropped: versions, T1, T3 and the push actions, T2 matching, the golden-set report.
- **T5 cannot write prices until the new ERP method exists.**
- **Golden set is thin:** one sample BOQ, and its only "expected" file is the parser's own result.
- **`runs.state` size with scans (S17)** is unmeasured; PDF/scan work on day 3 will show it.
- **Templates are unmarked and unpriced** (M-29, M-32): the review before Push is the only check.
- **Not yet clicked through:** Sprint 1 pages and the day-2 question card in a browser; the Docker package is untested.
- Notes: `cw.sh stop` also kills anything on :8200 and arq workers; tests never read the dev OpenRouter key; creating an ERP template also creates an Item `WI-<name>`.
