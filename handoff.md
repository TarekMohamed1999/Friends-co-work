# Handoff: Friends Co-worker

Where the project stands between sprints. Rewrite this file (do not append) at the end of every sprint and whenever work stops mid-sprint. Decisions go in [memory.md](memory.md), not here.

**Last updated:** 2026-11-17 · **Phase:** Sprint 2, end of day 4 · **Code:** `backend/` 240 tests, `frontend/` 64 tests, served at http://localhost:8200 (restarted on the day-4 code; no new migration).

## Where we are

- **Sprint 2 documents are approved** (M-54). Decisions M-19 to M-54 are in `memory.md`; build notes and staging results (S11–S13, S15, S18, S19) are in [doc 05 §16](docs/05-technical-design-sprint-2.md).
- **Days 2–3:** pause/resume, T1 on spreadsheets, versions and chat, package approval, T3, Push, T2 matching (see doc 05 §16).
- **Day 4 is done (code, committed):**
  - **Child runs:** an agent can run another agent for the same user, with its own cost and audit; a child's question reaches the parent's page.
  - **T2 complete:** matches by code, asks when two templates fit, the model chooses only from the shortlist, proposes a template with a breakdown for lines with none (copied from the closest template, completed by the model, items mapped to existing ERP Items, titles from T3). A close but not identical item name is **offered, never taken**.
  - **T5 pricing (`tender.pricing`), read and show:** purchase history by code, ages, currency rate the engineer confirms, unit conversion, average/last/lowest, similar items by the model; no price is written.
  - **Add all to Tender** (one `add_boq_lines` call after a confirmation; S13 passed), **package state**, **single-proposal edit**, ERP item picker API.
  - **BOQ review screen** with breakdown editor, per-line approval, Push approved and Add all, and the price view.
- **Not done:** T1's PDF and scan path and the vision comparison (**another Claude session builds it**, files `pdf_tables.py`, `boq_sheet.py`, `boq_parser.py`, `ocr*`); T5's Subcontractor Contract reference; T6 pipeline and chat; golden-set report; user guide; the **browser check** of all new pages (Claude's browser cannot reach this VM). Tarek can try http://192.168.1.95:8200: agents Tender → BOQ breakdown engineer (paste lines; enabled for `cw-test@friends.test`) and BOQ pricing.
- **Dev data:** agents `tender.boq_parser`, `tender.item_summariser`, `tender.breakdown_engineer` and `tender.pricing` are enabled on the dev database with model `deepseek/deepseek-v4.1-flash-1017`; `cw-test@friends.test` has grants on them and the Tender Engineer Civil role. Its password is only in an earlier session scratchpad.

## Next steps

1. **Day 5 (plan first, M-11):** T6 pipeline over child runs (T1 → T2 → T5), the "BOQ to Tender" card, then the Tender chat last (M-53); golden-set run and report (needs Tarek's BOQs); Arabic and phone smoke; user guide; merge the other session's T1 PDF/scan work and re-run all tests.
2. **ERP team (blocking T5 in real use):** give the Tender roles read access to Purchase Invoice, Purchase Order, Supplier Quotation and Currency Exchange (for example the Purchase User role); the test user currently gets 403 on all four, so **S18's read path is only tested against mocks**. Also: read access to UOM, a read method for contract rates per Item, and `update_tender_resource_rates` ([spec](docs/erp/01-update-tender-resource-rates.md)).
3. **Tarek:** send golden-set BOQs with the engineer-approved result; try the review screen, breakdown editor, Push and Add all in a browser; tell Claude if close item names should ever be taken automatically (today: never).
4. **Still open from Sprint 1:** Tarek's click-through and a Docker machine (Q1).

## Open questions

| Doc | Q | Topic | Needed by |
| --- | --- | --- | --- |
| 02 | Q25 | Acceptable cost per BOQ line and per BOQ | After the first full run |
| 02 | Q20 | More golden-set BOQs (incl. PDF and scans) | Needed by day 5 |
| — | — | ERP read access for T5 (purchasing documents, exchange rates) and UOM | Before T5 is used for real |
| — | — | ERP: contract rates per Item for the T5 subcontract reference | Optional |
| 01 | Q1 | Docker test machine | Before go-live |
| 01 | Q5 | Start date and working days | Confirm |
| 02 | Q12, Q13 | Department lesson checks; lesson scope | Before the memory sprint (Sprint 3) |

## Risks to watch now

- **Sprint 2 is too big for one week.** Cut line (doc 05 §14): Tender chat, phone polish, internet search and price lists. Not dropped: T6 pipeline, golden-set report.
- **T5 cannot write prices until the new ERP method exists**, and cannot read prices for a user without purchasing read access.
- **Most breakdown items will need an item code:** in a live run almost none of the model's item names matched an ERP Item exactly (names are bilingual, the library is large), so the engineer picks from the nearest items. The ask-for-code flow is therefore the main work on the review screen; consider an item-synonym list after the golden set.
- **Golden set is thin:** one sample BOQ with no engineer-approved result; T2/T3/T5 have only hard checks and mocks as tests.
- **T2's ask-when-two-fit rule** (within 0.15 of the best score) is untuned; capped at 10 questions per run.
- **Two sessions share the repo and the test database:** commit only your own files (no `git add -A`), and run the backend tests when the other session is not running them (a transient error appeared once).
- **`runs.state` size with scans (S17)** is unmeasured.
- **Templates are unmarked and unpriced** (M-29, M-32): the review before Push is the only check.
- **Not yet clicked through:** Sprint 1 pages and the day-2/3/4 pages in a browser; the Docker package is untested.
- Notes: `cw.sh stop` also kills anything on :8200 and arq workers; tests never read the dev OpenRouter key; creating an ERP template also creates an Item `WI-<name>`; the test user's ERP role cannot be changed by Claude (the change was refused), so ask the ERP admin.
