# Handoff: Friends Co-worker

Where the project stands between sprints. Rewrite this file (do not append) at the end of every sprint and whenever work stops mid-sprint. Decisions go in [memory.md](memory.md), not here.

**Last updated:** 2026-11-28 (docs only: BRD 1.28, M-75..M-85) · **Phase:** Sprint 2, day 5 in progress (pipeline built and tested, live run pending) · **Code:** `backend/` 266 tests, `frontend/` 75 tests, served at http://localhost:8200 (restarted on the day-4 code; no new migration).

## Where we are

- **Learning Part A built (Nov 28, branch `claude/learning-part-a`, M-85, not merged):** migration 0006 (`learning_events`, `learned_mappings`, `model_cache`), `services/learning.py` with write-only hooks (edit diffs, approvals, rejections, chosen ERP item, style answer, push). Backend 342 tests pass. **Part C must include the learning-event retention rule (M-86: `retention.learning_days` 365, keep events behind approved rules).** **Next: wait for Tarek, then Part B (breakdown optimisation).** Tarek runs the baseline/golden-set tests himself (M-85); the runner and steps still need to be prepared.

- **Next-work scope added to the PRD (BRD 1.25, M-75..M-80, Nov 28, docs only, no code changed):** gates stay as built and no auto-pass (§8.17); mining and continuous learning with token savings (§8.18); breakdown agent optimisation approved (§8.19); per-stage verifiers and rate benchmark confirmed (§8.20); QTO stage after the learning work, tolerance per run (default 0%) and per trade (§8.21). The Sprint 2 technical design (doc 05) is unchanged because nothing built changed; each new piece needs its own plan and design before building.

- **Sprint 2 documents are approved** (M-54). Decisions M-19 to M-54 are in `memory.md`; build notes and staging results (S11–S13, S15, S18, S19) are in [doc 05 §16](docs/05-technical-design-sprint-2.md).
- **Days 2–3:** pause/resume, T1 on spreadsheets, versions and chat, package approval, T3, Push, T2 matching (see doc 05 §16).
- **Day 4 is done (code, committed):**
  - **Child runs:** an agent can run another agent for the same user, with its own cost and audit; a child's question reaches the parent's page.
  - **T2 complete:** matches by code, asks when two templates fit, the model chooses only from the shortlist, proposes a template with a breakdown for lines with none (copied from the closest template, completed by the model, items mapped to existing ERP Items, titles from T3). A close but not identical item name is **offered, never taken**.
  - **T5 pricing (`tender.pricing`), read and show:** reads purchases, exchange rates and **Approved Subcontractor Contract prices (M-55) with a read-only service account (M-58)**; the engineer sees **only the final rate, basis, document count and flags (M-57)**, never suppliers, documents, dates or individual prices (kept in `run_private`, server only); average/last/lowest/typed; similar items by the model; no price is written.
  - **Add all to Tender** (one `add_boq_lines` call after a confirmation; S13 passed), **package state**, **single-proposal edit**, ERP item picker API.
  - **BOQ review screen** with breakdown editor, per-line approval, Push approved and Add all, and the price view.
- **Not done:** T1's PDF and scan path and the vision comparison (**another Claude session builds it**, files `pdf_tables.py`, `boq_sheet.py`, `boq_parser.py`, `ocr*`); T5's Subcontractor Contract reference; T6 pipeline and chat; golden-set report; user guide; the **browser check** of all new pages (Claude's browser cannot reach this VM). Tarek can try http://192.168.1.95:8200: agents Tender → BOQ breakdown engineer (paste lines; enabled for `cw-test@friends.test`) and BOQ pricing.
- **Dev data:** agents `tender.boq_parser`, `tender.item_summariser`, `tender.breakdown_engineer` and `tender.pricing` are enabled on the dev database with model `deepseek/deepseek-v4.1-flash-1017`; `cw-test@friends.test` has grants on them and the Tender Engineer Civil role. Its password is only in an earlier session scratchpad.

- **To-do list for every agent (M-60, done in code, not yet committed; server restarted on it Nov 17):** T1, T2, T3 and T5 now show a to-do list (the platform writes it; see doc 05 §16). Restart the server (`cw.sh`) and run a Tender agent to see it. Not checked in a browser.
- **Department Runs tab (was a placeholder, done in code, not yet committed):** it now lists the department's recent runs (agent, status, summary, time; each opens the agent page on that run). `GET /runs` got a `department` filter and returns the agent names; child runs are hidden. Admins see everyone's runs, others only their own.
- **Push feedback and the ERP item-group rule (M-61, done in code, not committed):** push status shows on each template; T2, the item picker and Push follow the ERP's Item Group rule per part (doc 05 §16). Runs made before this keep their wrong-group lines: Push now blocks them with the reason, and the engineer picks a fitting Item.

- **Usage page per agent, per model and per task, with time spent per run (FR-USE-06, PRD 1.13; done in code, not committed, not checked in a browser):** `GET /admin/usage` got `agent`/`model` filters, new `GET /admin/usage/tasks` (one row per run, `duration_ms` from the run's active time); page `/admin/usage` has three tables with click-to-filter. Backend usage tests pass (8); frontend `package.test.tsx` has 2 failing tests that are not from this change (other session's work).

- **Day 5, built and committed (not yet run live):** the **BOQ to Tender pipeline** (agent `tender.boq_to_tender`: T1 → T2 → T5 as child runs, file copied, steps left out or stopped with a clear message, 1-hour budget), its **package screen** and highlighted card on the Tender tab, the **pipeline golden-set runner** (`python -m app.eval tender.pipeline ...`), and the **user guide** in English and Arabic ([06](docs/06-user-guide-tender.md), [ar](docs/06-user-guide-tender.ar.md)). To use it: enable `tender.boq_to_tender` in Admin > Agents (same model connection) and grant it to the Tender users. **Blocked:** the live run needs the `cw-test` password (resetting it was refused, so Claude cannot run it) and gives the first cost per line (Q25). Tender chat: not started (optional, M-62).

- **T2 item retrieval (agentic RAG, M-63, built, not run live):** suggested breakdown items are searched in the ERP with model-written search words, judged by a model and verified by code; the best real item appears as **"Suggested item"** with a reason and is taken only when the engineer clicks Accept. Prompt `t2-3`. Hit rate and extra cost on real BOQs not measured yet (needs a live run). Open: a local vector index (pgvector).

- **Tender chat (M-64, built, not run live):** the Chat tab starts agents from plain words and a file, lists recent runs and reports how a run is going (no prices, no ERP tools). **Admin must enable `tender.orchestrator` with a (cheap) model in Admin > Agents** (it now appears in that list), otherwise the tab says it is not switched on. Live check needs the `cw-test` password.

- **Breakdown style per item, live (M-66, M-67, built, not run live):** T2 and BOQ to Tender ask "self implementation or subcontract" for each item with no template, after the titles; the style leans the breakdown (it follows existing ERP templates of that style) and items appear on the page one after another with live progress (prompt `t2-4`). T5 and T1 are not item-by-item live yet.

- **Consistency reviewer (M-69, built, not run live):** an internal reviewer inside T2 makes similar proposed items' breakdowns near-similar after the per-item loop, lists every change with its reason on the item and keeps the original for Undo (prompt `t2-5`). Quality on real BOQs not measured.

- **Inventory, librarian, precedents, price lists (M-70, built, not run live):** new **Inventory** tab (typed documents, indexing with embeddings in pgvector), an internal **librarian** that finds relevant passages for T2 ("Based on" on items) and price list rows for T5, and **precedents** from approved pushes. **Admin must switch on the Inventory indexer in Admin > Agents with a connection and model** (the embedding model `openai/text-embedding-3-small` must be reachable through that connection with zero retention: not yet verified), and production Postgres needs the pgvector image (compose updated). Migration 0005 runs on restart. Scans are not indexed yet.

- **Sprint 2 closeout (M-72, Nov 18, built, not run live; app restarted, `tender.price_search` enabled on dev for the pricing agent's users):** internet price search (per item, engineer-started, doc `agents/tender-price-search.md`); labour/equipment/subcontract rates from earlier Tenders; live progress in T5 and scanned T1; scanned PDFs in the Inventory (needs an image-capable indexer model); reader health check on the admin Health page. **S21 passed** (embeddings and web search with zero retention forced). Backend 331, frontend 94. **Still open in S2:** live golden-set run (needs a test-user password) and cost per line (Q25), the real read-only reader account, UOM read, `update_tender_resource_rates`, browser click-through, production `vector` extension, subcontract rate per Item (ERP method).
- **Engineer-style T2 breakdown (M-73, Nov 18, built, not run live):** prompt `t2-7` (analysis of the item first, resources from the method of execution, unit and basis on every suggested line, shown under the line), the BOQ unit is given to the model, and the call runs at temperature 0. **M-74 (same day):** the retrieval judge also sees the suggested unit, and the consistency reviewer sees each line's unit and basis and writes a new basis when it changes a quantity (prompt `t2-8`). Step 2 (norms per trade, trade classifier, code validator with retry, breakdown scoring) is proposed and needs a plan. Backend 334 tests, frontend 94.
- **Docs consolidated (M-71, Nov 17):** doc 05 sections 1–15 now describe the as-built Sprint 2 (agents table, D26–D30, diagram, T2 loop flow, migrations 0003–0005, components C31–C33, API, security, tests, S21, risks, actual work breakdown); the BRD is 1.21 (roadmap, §13.1 as-built, US-31..37, release status, KPIs, traceability, glossary). **Rule: every change updates the technical design body and the other docs in the same piece of work** (CLAUDE.md).

## Next steps

-1. **Part B (breakdown optimisation, FR-BKD) after Tarek says go**, then Part C (reuse, mining, cost report). Defaults are in M-85. Before Part B: Tarek's baseline run.
0. **M-73 step 2 (needs a plan and Tarek's approval):** a norms table per trade owned by the engineers (cement, sand, aggregate, bricks, mortar, tiles, paint, waste, productivity, confirmed against Egyptian practice), a trade classifier that loads it, a code validator with one retry, and breakdown scoring on the golden set. Tarek: run T2 on a few items and judge the basis lines.
1. **Day 5 rest:** live run of the pipeline and the golden-set report (needs a test-user password or Tarek's run, and his BOQs), the optional Tender chat (last, M-53/M-62), browser check of the package screen in Arabic and on a phone; merge the other session's T1 PDF/scan work and re-run all tests.
2. **ERP admin (needed before T5 is used for real):** create the dedicated **read-only pricing reader account** (read on Purchase Invoice, Purchase Order, Supplier Quotation, Currency Exchange, Subcontractor Contract; no write role) and put it in `.env` as `CW_PRICING_ERP_USER` / `CW_PRICING_ERP_PASSWORD`. **Dev now uses `cw-test@friends.test` as that account**, so replace it, and then **remove Purchase User from `cw-test`** (engineers must not read purchases; while `cw-test` is both an engineer and the reader, "engineers cannot read purchases" cannot be tested live). Also open: read access to UOM and `update_tender_resource_rates` ([spec](docs/erp/01-update-tender-resource-rates.md)). Contract prices are tested only against mocks until the real account exists.
3. **Tarek:** send golden-set BOQs with the engineer-approved result; try the review screen, breakdown editor, Push and Add all in a browser; tell Claude if close item names should ever be taken automatically (today: never).
4. **Still open from Sprint 1:** Tarek's click-through and a Docker machine (Q1).

## Open questions

| Doc | Q | Topic | Needed by |
| --- | --- | --- | --- |
| 02 | Q25 | Acceptable cost per BOQ line and per BOQ | After the first full run |
| 02 | Q20 | More golden-set BOQs (incl. PDF and scans) | Needed by day 5 |
| — | — | The real read-only pricing reader account (M-58); UOM read access | Before T5 is used for real |
| — | — | Settled (M-59): the age limit applies to contract prices; only Approved contracts count (Tarek confirmed the age rule; Approved-only still read from his "yes") | Confirm Approved-only |
| 01 | Q1 | Docker test machine | Before go-live |
| 01 | Q5 | Start date and working days | Confirm |
| 02 | Q12, Q13 | Department lesson checks; lesson scope | Before the memory sprint (Sprint 3) |

## Risks to watch now

- **Sprint 2 is too big for one week.** Cut line (doc 05 §14): Tender chat, phone polish, internet search and price lists. Not dropped: T6 pipeline, golden-set report.
- **T5 cannot write prices until the new ERP method exists.** It holds a service credential that reads all purchasing and contract data (accepted, M-58); keep it read-only and rotate it. The dev ERP's purchase history is all from 2024, so every price shows as "old" (no recent price) until newer documents exist.
- **Breakdown quantities are the model's own (M-73):** the basis makes them checkable but no norm table or code check exists yet; quantities starting "assumed:" need the engineer's look.
- **Most breakdown items will need an item code:** in a live run almost none of the model's item names matched an ERP Item exactly (names are bilingual, the library is large), so the engineer picks from the nearest items. The ask-for-code flow is therefore the main work on the review screen; consider an item-synonym list after the golden set.
- **Golden set is thin:** one sample BOQ with no engineer-approved result; T2/T3/T5 have only hard checks and mocks as tests.
- **T2's ask-when-two-fit rule** (within 0.15 of the best score) is untuned; capped at 10 questions per run.
- **Two sessions share the repo and the test database:** commit only your own files (no `git add -A`), and run the backend tests when the other session is not running them (a transient error appeared once).
- **`runs.state` size with scans (S17)** is unmeasured.
- **Templates are unmarked and unpriced** (M-29, M-32): the review before Push is the only check.
- **Not yet clicked through:** Sprint 1 pages and the day-2/3/4 pages in a browser; the Docker package is untested.
- Notes: `cw.sh stop` now stops Redis gracefully (`redis-cli shutdown save`; falls back to TERM) so the append file is not left half-written (M-86); it also kills anything on :8200 and arq workers; tests never read the dev OpenRouter key; creating an ERP template also creates an Item `WI-<name>`; the test user's ERP role cannot be changed by Claude (the change was refused), so ask the ERP admin.
