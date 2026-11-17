# Problem Definition: Friends Co-worker — Sprint 2: Tender agents

Nov 17, 2026 · Tarek Mohamed · Status: approved (M-54)

> Part of: [02 BRD & PRD](02-brd-prd.md) · Previous: [01 Sprint 1](01-problem-definition-sprint-1.md) · Next: [05 Technical Design, Sprint 2](05-technical-design-sprint-2.md) · Agent specs: [agents/](agents/)

## 1. Problem statement and impact

When a client sends a Bill of Quantities (BOQ), the Tender team turns it into a priced Tender in ERPNext by hand: they read hundreds of lines, find or create a Work Item Template for each line, build the cost breakdown (materials, labour, subcontract, equipment), look up prices from past purchases, and type everything into the Tender. This is the slowest and most error-prone step in bidding, and the Tender has a deadline.

Sprint 1 built the platform (sign-in, departments, runs, approvals, budgets, audit). Sprint 2 puts the first real agents on it, in the Tender department: from one BOQ file to a Tender that an engineer reviews and approves on one screen.

**User story.** As a Tender engineer, I want to upload a client BOQ and get back a Tender whose lines are matched to our templates, broken down and priced from our own purchase history, so that I only review and correct instead of typing, and nothing reaches the ERP until I approve it.

**Impact if unsolved:**

- **Bids take longer.** The engineer's time goes to data entry, not to judging cost and risk.
- **Inconsistent templates.** Each person names and breaks down the same work differently, so the template library fills with near-duplicates.
- **Stale or missing prices.** Rates depend on what the engineer remembers; supplier history in the ERP is not used.
- **The platform stays a demo.** Sprint 1's test agent proves the controls, but no department gets value until a real agent runs.

## 2. How it works today

The Tender path is manual in the ERP, but a working prototype of most of it already exists in contracting-hub. Measured on 17 Nov 2026, read-only.

| Area | Finding | Evidence |
| --- | --- | --- |
| ERP write surface | The contracting app already exposes what the agents need: `list_work_item_templates`, `list_item_options`, `create_work_item_template_draft`, `create_work_item_template` (priced lines, total must match within 0.05), `create_resource_item` (labour, subcontract, equipment only), `add_boq_lines` (groups and lines, skips numbers already on the Tender, reports lines whose template is missing), `update_tender_boq_quantities`, `create_revised_version`. All run as the calling user. | `contracting/api/external/v1.py`, `_tender.py` |
| Hard dependency | A Tender line **needs a template**: `add_boq_lines` leaves out any line whose template does not exist. So the order is fixed: parse → match or create templates → add lines. | `_tender.py`, `add_boq_lines` |
| Templates are live | A Work Item Template V2 has no draft state; one created by an agent can be used by anyone at once. `create_work_item_template_draft` makes only name, unit, category and description. | `create_work_item_template_draft` docstring; BRD Q17 |
| Production library | 311 Work Item Templates V2 in the production ERP when last exported (20 Oct 2026). | `contracting-hub/samples/production/` |
| Prior art | contracting-hub holds about 3,800 lines of working code for this path: an Excel BOQ parser, template matching with a model vote, a template-title summariser with written rules, an item mapper and a breakdown-sheet reader. It has a tests folder but its accuracy has never been measured on a golden set, and it has no git history. | `contracting-hub/backend/app/intake/`, `docs/template-rules.md` |
| Template rules | Agreed 22 Oct 2026: one template per breakdown block, priced for one unit; a general (not project-specific) Arabic title of at most 120 characters, in which every number must appear in the source; no invented words. | `docs/template-rules.md` |
| A real BOQ | One client workbook: sheets BOQ (218 rows, 72 numbered lines), a breakdown library sheet (17,542 rows), offers, summary and materials sheets. BOQ rows are messy: sections in Arabic ordinals ("أولا"), sub-items a/b/c/d under one number, the unit of measure repeated in the text, merged cells. This workbook also carries two price columns and totals, so it is a priced workbook, not a pure client BOQ (client BOQs arrive without rates, M-22); T1 ignores those columns. | `samples/` workbook (B.D اللؤلؤة), read with openpyxl |
| A prior model run | A model matched 83 BOQ lines to templates with a confidence and a reason each; the run used a **free** model, which Sprint 1 rules out. | `samples/results/boq-model-run*.json` |
| Platform | Run engine, approvals, budgets, audit and the agent page exist. Missing for these agents: questions with options, chat with versions, a child run started by another agent, one-screen package approval, edit before approve. | handoff.md; BRD §8.5, §8.6 |
| Golden set | One sample BOQ with prior results exists; Tarek has more and will supply them during the sprint (Q20). | Tarek, 17 Nov |

## 3. Gaps and decisions

| # | Gap or question | Decision (17 Nov 2026) |
| --- | --- | --- |
| G1 | Split Tender over two sprints? | **No: all six Tender agents stay in Sprint 2** (Tarek, Q16 / M-19). Claude advised splitting; the risk is recorded in section 9 and the technical design carries a cut line. |
| G2 | Where does agent memory go? | **Its own short sprint after Sprint 2** (Tarek, Q11 / M-20). Corrections made in Sprint 2 are stored as feedback so memory can learn from them later. |
| G3 | Golden set | Tarek supplies real BOQs with the engineer-approved result during the sprint (Q20 / M-21). Development starts on the contracting-hub sample. |
| G4 | Build from scratch or reuse the hub's code? | **Proposed, not yet decided:** port the hub's logic (parser, matching, summary rules, item mapping) into agent tools and keep its rules file as the source of the prompts, with tests. Needs Tarek's confirmation (Q24). |
| G5 | Who approves? | Unchanged from Sprint 1: the engineer who runs the agent approves; every ERP write is a separate proposal; nothing is submitted (BR-02). |

## 4. Target outcome

At the end of the sprint, a Tender engineer opens the Tender tab, picks a Tender, uploads a BOQ (Excel, ODS or PDF) and starts the Tender agent. The agent reads the BOQ, matches each line to an existing template, drafts titles and breakdowns for the lines with none, prices each breakdown line from purchase history with the supplier shown, and asks the engineer a question when two choices are close. The engineer reviews one screen, edits or rejects lines, and approves the package. Only then are the new templates and resource items created and the lines added to the Tender, each as its own recorded proposal.

```mermaid
flowchart LR
  F["BOQ file"] --> T1["T1 Parse"]
  T1 --> M{"Template in ERP?"}
  M -->|yes| T2["T2 Breakdown"]
  M -->|no| T3["T3 Title"] --> T2
  T2 --> T5["T5 Prices + suppliers"]
  T5 --> R["One review screen"]
  R -->|approve| T4["T4 Create templates and items"]
  T4 --> L["Add Tender lines"]
  Q["Agent question<br/>or chat correction"] <-.-> R
  T6["T6 Orchestrator"] -.-> T1
```

## 5. Scope

**In scope:**

- Six Tender agents, T1 BOQ parser, T2 breakdown engineer, T3 item summariser, T4 template pusher, T5 pricing agent, T6 Tender orchestrator, each as its own agent that also runs alone, specified in [agents/](agents/).
- Platform additions the agents need: questions with options (FR-AGT-11), chat with new versions (FR-AGT-12, 13), edit before approve (FR-AGT-08), package approval (FR-APR-06), department orchestrator chat and child runs (FR-ORC-01), the BOQ review screen.
- Optional price sources when T5 finds no recent price: an engineer-triggered internet search and uploaded price lists kept on the platform (FR-PRC-02..05, M-42); both on the cut line.
- A golden-set evaluation for T1, T2 and T5, run from the command line and stored with each model and prompt version.
- Model selection per agent under the zero-retention rule (Q21), measured on the golden set.

**Out of scope (and where it goes):**

- Agent memory and lessons (MEM) → its own sprint after Sprint 2 (M-20).
- Contracting agents → the sprint after memory.
- Extra Tender agents (documents reader, BOQ revision comparer, Tender checker) → later, after the six work.
- Submitting or completing a Tender, and creating a Tender itself → stays a person's action in the ERP.
- Creating material (stock) items → flagged for the stock department, never created (BRD §13.1).
- Report and dashboard builder → later.

## 6. Definition of Done

- [ ] T1–T6 run on staging against the ERP test site, each alone and through T6, as a user who has only Tender permissions.
- [ ] On the golden set, T1 line extraction and T2 template matching each reach **at least 95%** against the engineer-approved result; T5 rates equal the ERP source documents in every case (rates are read by code).
- [ ] Every number in a proposed template title and breakdown line appears in the source, checked by code (no invented values).
- [ ] No ERP write happens without an approved proposal; a test proves it for each of the six agents. Nothing is submitted.
- [ ] An agent question, a chat correction with a new version, edit before approve, and package approval each work end to end in the browser, in English and Arabic.
- [ ] Zero-retention enforced and recorded on every model call of every run; cost per BOQ line is reported on the Usage page.
- [ ] A run of the full chain on the sample BOQ is timed against the engineer's manual time for the same BOQ, and both are recorded.
- [ ] Automated tests green; documents (BRD, design, agent specs, handoff) updated; demo to the Tender team; a one-page user guide in Arabic and English.

## 7. Success metrics

| Metric | How measured | Target | Baseline |
| --- | --- | --- | --- |
| Line extraction accuracy (T1) | Golden set: lines, numbers, units, quantities equal to the approved result | ≥ 95% | unmeasured; the hub's parser is the starting point |
| Template match accuracy (T2) | Golden set: right template chosen, or correctly "none" | ≥ 95% | the hub's model run exists but used a free model |
| Rate accuracy (T5) | Chosen rate equals the cited ERP document's rate | 100% | n/a |
| Data-entry time | Stopwatch: engineer's manual time vs. upload-to-approval time on the same BOQ | at least 50% less (to confirm with the Tender team) | unmeasured; measure on the first golden BOQ |
| Engineer edits per 100 lines | Edits made on the review screen | falling over the sprint | unmeasured |
| Unapproved ERP writes | Audit vs. ERP | 0 | 0 |
| Cost per BOQ line | Usage page, USD and EGP | under an amount set after the first full run (Q25) | unmeasured |

Baselines are unmeasured until the first golden BOQ is timed by hand; the target for time saved is a proposal and needs the Tender team's agreement.

## 8. Constraints and assumptions

| # | Constraint or assumption | Consequence |
| --- | --- | --- |
| C1 | All model calls use zero-retention, no-training endpoints (BR-03, enforced in Sprint 1). | The free models the hub used are not allowed; model choice per agent comes from the golden set (Q21). |
| C2 | Spreadsheet numbers are read by code, not by the model. | The model structures and judges; it never types a quantity or a rate. |
| C3 | Templates are live as soon as they exist, and AI-created templates are **not marked** (Q17 answered: no marking, M-32). | The review screen before approval is the only check, so T2/T3/T4 must make that review thorough. |
| C4 | Prices belong to each Tender, not to templates (M-29). The contracting v1 API has no method to set rates on a Tender's resource rows. | T5 can show prices; writing them waits for a new contracting method (an ERP change) and, if not ready, for Q18 and may need a new method in the contracting app. |
| C5 | Assumption: BOQ lines carry their own number and a unit that maps to an ERP UOM. | A unit with no UOM match becomes a question to the engineer, not a guess. |
| C6 | Assumption: the engineer's session is valid for a whole run (ERP login lasts 60 hours). | Long runs do not need re-login; a run that waits for an answer expires after 24 hours (M-16). |
| C7 | Dev VM: 4 CPU, about 9.5 GB RAM shared with the ERP. | BOQs of many hundreds of lines are processed in batches; the run engine already limits workers to two. |

## 9. Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Six agents and five platform features in one week do not fit (G1) | High | Sprint overruns or ships thin | Build order T1 → T3 + T4 → T2 → T5 → T6 with the platform pieces each needs; a cut line in the design; stop and report at the end of each day |
| Quality is below 95% on messy real BOQs (sub-items, merged cells, scans) | Medium | Engineers distrust the output | Code parses spreadsheets; the model only fills gaps; evidence on every line; golden set run after every prompt or model change |
| Few golden samples early | Medium | Accuracy cannot be proven | Use the hub's sample first; Tarek supplies more; report the sample size next to every accuracy number |
| Zero-retention list limits strong vision/reasoning models | Medium | Higher cost or lower accuracy | Q21 discussed with the first measured results |
| AI-created templates pollute the live library | Medium | Near-duplicate or wrong templates used in bids | Reuse-before-create (similar templates first), the hub's title rules enforced by code, creation only after approval; no marking in the ERP (M-32), so the pre-approval review is the control |
| The write method for Tender rates does not exist yet (pricing rules are settled, M-41, M-44, M-45) | High | T5 cannot finish | Build T5's read-and-show part first; decide rules before day 4 |
| Porting the hub's code brings its gaps | Medium | Hidden bugs | Port with tests; compare against the hub's saved results |

## 10. Open questions and next steps

| # | Question | Owner | Needed by |
| --- | --- | --- | --- |
| Q17 | **Answered (M-32):** no marking of AI-created templates. | Tarek | Answered |
| Q18 | **Answered (M-29):** prices land on the Tender's own resource rows, not on templates. Open: the contracting method to write them (an ERP change to review). | Tarek | Day 3 (decide who adds the method) |
| Q19 | Pricing rules: which documents count, how old a price may be, last / lowest / average, per project or company-wide. | Tarek with the Tender team | Day 3 (before T5) |
| Q21 | Zero retention and model choice per agent. | Tarek | Day 2 (before T1 runs live) |
| Q24 | Reuse the hub's parser, matching and title rules as the base (G4)? | Tarek | Day 2 |
| Q25 | Acceptable cost per BOQ line and per BOQ. | Tarek | After the first full run |
| Q20 | Golden set: more BOQs with approved results. | Tarek | Ongoing; first extra sample by day 3 |

Next steps:

1. Tarek reviews this document, the agent specs and the technical design.
2. Day 2: platform additions (child runs, questions) and T1 with the golden-set runner.
3. Day 3: T3 and T4, then T2.
4. Day 4: T5 and the review screen.
5. Day 5: T6, hardening, demo, user guide, handoff.
