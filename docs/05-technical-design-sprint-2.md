# Technical Design: Friends Co-worker — Sprint 2: Tender agents

Nov 17, 2026 · Tarek Mohamed · Status: approved (M-54); **sections 1 to 15 consolidated to the as-built state, updated after M-73 (Nov 18, 2026)**. Where the approved plan and the build differ, the text now says what is built; the dated history stays in section 16.

> Part of: [02 BRD & PRD](02-brd-prd.md) · Problem: [04 Problem Definition, Sprint 2](04-problem-definition-sprint-2.md) · Platform: [03 Technical Design, Sprint 1](03-technical-design-sprint-1.md) · Agent specs: [agents/](agents/)

## 1. Design summary

Sprint 2 adds the Tender agents and the platform features they need on top of the Sprint 1 run engine, gateway and approvals. The approach: **keep one run engine and extend it**, not build a second one. A run can pause for a question, continue after a chat correction, publish partial output while it works, and start child runs. As built, the Tender agents are:

| Agent | Slug | Kind | Model use |
| --- | --- | --- | --- |
| T1 BOQ parser | `tender.boq_parser` | code-driven | none for spreadsheets and text PDFs; a vision or OCR step for scans |
| T2 Breakdown engineer | `tender.breakdown_engineer` | code-driven, per-item loop | titles, per-item breakdown, item retrieval, consistency review |
| T3 Item summariser | `tender.item_summariser` | code-driven | titles in batches, checked by code |
| T5 Pricing | `tender.pricing` | code-driven | similar-item pick and price-list judge only; rates are code |
| Internet price search | `tender.price_search` | code-driven, engineer-started | one call with the web-search plugin; item name and unit only |
| T6 BOQ to Tender | `tender.boq_to_tender` | code-driven pipeline | none |
| Tender chat | `tender.orchestrator` | model loop (kind orchestrator) | routes plain words to the agents above; no ERP write tools |
| Internal, no card: consistency reviewer, item retrieval, librarian | inside T2/T5 | model + code | see C32, C33 |
| Internal, hidden: inventory indexer | `tender.indexer` | code-driven | embeddings only |

T4 is not an agent (M-33): it is the Push and Add-all actions. The chain T1 → T2 (with T3's rules inside) → T5 is a **coded pipeline** (T6) with a model only where code cannot do the step.

Invariants (unchanged from Sprint 1, and tested again for every new agent):

1. No ERP write without an approved proposal; only the executor writes; submit, cancel and delete are denied in the gateway.
2. Every model call goes through the one gateway (zero retention, budget, audit).
3. Agents act as the signed-in user; a child run uses the same session as its parent.
4. Spreadsheet numbers, quantities and rates come from code, never from a model.
5. Uploaded documents are data, not instructions.
6. A model's choice is accepted only if code verifies it (a number from a shortlist, a real retrieved candidate, a real document); a model never takes an ERP Item for the engineer (M-38) and never sees a price, supplier or document list.
7. Reference material (the Inventory, precedents from approved pushes) is retrieved at run time and labelled; it is not agent memory or a lesson and never changes an agent's rules (BRD rules 9 and 10).

What exists and is reused: `services/runs.py` (create/execute, explain), `agents/` framework and registry, `AgentContext.propose`, `services/proposals.py` (atomic claim, drift check, expiry), `llm/` gateway, `erp/gateway.py` (`read_method`, `call_method`), file intake, SSE events, the agent page and the approvals pages. The Sprint 1 schema already holds `runs.parent_run_id`, `runs.state`, the run statuses `awaiting_input` and `superseded`, `conversations` and `messages`.

What is new: migration 0003 (questions, messages, outputs, package order on proposals), **0004 (`run_private`)** and **0005 (Inventory, pgvector)**; the pause/resume, version and partial-output mechanics, child runs, package approval, the agents above, the pricing reader, the Inventory with embeddings, and the BOQ review and package screens.

### Decisions that go beyond or differ from the requirements

| # | Point | Requirement wording | Proposed design | Why |
| --- | --- | --- | --- | --- |
| D17 | Reuse of contracting-hub code | BRD §13.1 lists the agents only | Port the hub's logic into agent tools under `agents/departments/tender/` (BOQ sheet parser, template shortlist and matching, title rules and checks, item mapper). Port with tests and compare with the hub's saved results. Do not import the hub as a package. **Needs confirmation (Q24).** | About 3,800 lines of working code already exist for this path; rewriting loses its handling of Arabic BOQ quirks. |
| D18 | Pause and resume | FR-AGT-11 | `ask_user` is a tool that stops the SDK run (`tool_use_behavior` with `stop_at_tool_names`); the engine saves `result.to_input_list()` in `runs.state`, sets `awaiting_input`, and `POST /runs/{id}/answer` enqueues `resume_run`, which continues with the saved input plus the answer. **To verify first (S11).** | Uses the SDK's own stop mechanism; no custom state machine around the model loop. |
| D19 | Versions | FR-AGT-12, 13 | Every output is a row in `run_outputs` (version, reason). A chat correction or an edit creates version n+1 and sets that version's pending proposals to `superseded`. `runs.output` always holds the latest. | Earlier versions stay readable (M-15) and proposals never refer to a replaced result. |
| D20 | Child runs | FR-ORC-01, D13 | Child runs run **inline in the parent's worker job, one after another**, each with its own `runs` row, cost cap, audit and proposals. Files are shared by reference (`run_files` rows pointing at the parent's stored file). The orchestrator does not use `agent.as_tool()`. | `as_tool()` would hide the sub-run from our audit and budgets. Queuing children as separate jobs could deadlock with only two workers. |
| D21 | T6 is mostly code | BRD §13.1 T6 "runs the chain" | The BOQ-to-Tender package is a **coded pipeline** (T1, then T2, T3 for lines with none, then T5), with state in the parent run. A model is used only for free-text chat routing. | Deterministic, cheap, testable, and keeps numbers out of the model. The chat can still call each agent. |
| D22 | Package approval | FR-APR-06 | Proposals get `package_run_id` and `position`. "Approve package" executes the proposals in order using the existing `proposals.approve` (so every write keeps its own claim, re-checks and audit event) and stops at the first failure. Later proposals can refer to earlier results with `{"$ref": "<proposal id>"}`, resolved by the executor. | `create_work_item_template_draft` may rename a template with a suffix; `add_boq_lines` must use the name the ERP actually returned. |
| D23 | Edit before approve | FR-AGT-08 | **Package level:** the engineer edits the review table; saving creates output version n+1 (D19) and T4 builds proposals from the latest approved version. **Single proposal:** `PATCH /proposals/{id}` for fields the preview declares editable, re-validated and audited with before and after. The single-proposal edit is on the cut line. | Most edits happen on the review screen, before any proposal exists. |
| D24 | Pricing writes | BRD Q18 | T5 reads and shows prices in Sprint 2. Prices land on the **Tender's resource rows**, never on templates (M-29, Q18 answered). Writing them needs a contracting method that does not exist (`update_tender_resource_rates`, an ERP change specified in [erp/01-update-tender-resource-rates.md](erp/01-update-tender-resource-rates.md) and reviewed separately); until it exists T5 writes nothing. | Avoids inventing an ERP write path. |
| D25 | Question and pricing settings | FR-AGT-11, Q19 | New settings: `question.expiry_hours` (24) and `pricing.*` rules (documents, maximum age, pick rule, scope), editable by the admin. | Config is data, capability is code. |
| D26 | Price access | FR-PRC-01 | T5 reads purchases, exchange rates and Approved Subcontractor Contract prices with **one read-only service account** (`Caller.PRICE_READER`, writes refused by policy), not as the user; the engineer sees only the final rate, basis, document count and flags (M-55, M-57, M-58). Documents behind a rate live in `run_private`, which no API reads. | Engineers' ERP roles cannot read purchases; showing them would leak supplier prices. |
| D27 | Internal agents | FR-AGT-14, 15 | Consistency review, item retrieval, the librarian and the indexer are internal: no card, own cost and audit; memoized per run; each model choice verified by code (M-63, M-69, M-70). | Keeps T2 readable and each step testable. |
| D28 | Item-by-item progress | FR-AGT-16 | Code-driven agents publish a partial output (`ctx.publish_partial`), shown read-only while the run works; the server still refuses edits to an unfinished run (M-67). | The engineer sees items one after another. |
| D29 | Inventory and precedents | FR-INV-01..06 | Typed documents embedded into pgvector (`vector(1536)`, hnsw cosine) by an indexer run; the librarian retrieves per item; precedents are created only from engineer-approved pushes (M-70). Replaces the planned `price_lists` tables. | Embeddings now; price lists are one document type. |
| D30 | Breakdown style | FR-AGT-15 | Self or subcontract is asked per item and leans the breakdown using existing ERP templates of that style; it is not a hard filter (M-66, M-67). | A subcontract item may still have materials; the ERP templates show the balance. |
| D31 | Price sources for every part | FR-PRC-02, 06, 10 | Materials: purchases, contracts, price lists. Labour, equipment, subcontract: **earlier Tenders' resource rows** (source "Tender rate", read by the price reader, same age limit) and price lists. **Internet search** is engineer-triggered per item, its own agent and run; results are references and a chosen one becomes a typed rate flagged "from the internet" (M-72). | No purchase history exists for those parts; the ERP's own past Tenders do. |

### Changes after review with Tarek (17 Nov 2026)

The agent specs were reviewed one by one; these decisions change the table above where they differ (the decision numbers are in `memory.md`):

- **D22 (package approval) is simplified.** There is no single "approve package" execution. The engineer confirms **Push** (one template) or **Push approved** (all ticked templates), and later **Add all to Tender**, each behind a confirmation that lists what will be created (M-33, M-34, M-36, M-52). Each write is still its own proposal. Because the Tender lines are added **after** the templates exist, `add_boq_lines` can use the template names the ERP actually returned, so the `{"$ref"}` mechanism may not be needed; keep it only if a step still has to chain two writes in one confirmation. Package ordering columns stay (`position`) for display.
- **T4 is not an agent** (M-33): no child run, no model. It is the two push actions on the review screen. It creates **no Items** (M-38).
- **D23 (edit before approve):** the review screen edits at line level, including **adding, editing and removing breakdown lines** with an ERP item picker (M-35) and entering a missing item code on the screen (M-39). The single-proposal edit stays on the cut line.
- **Approval is per line** with a "select all without flags" action (M-52).
- **T6 chat is built last** and is first on the cut line (M-53).
- **Pricing:** prices land on the Tender's resource rows through a new ERP method (M-29, M-46, [erp/01-update-tender-resource-rates.md](erp/01-update-tender-resource-rates.md)); price sources, age limit, default average and the engineer-confirmed exchange rate are in M-41, M-44, M-45. Optional internet search and uploaded price lists (M-42, M-43) add the `price_lists` tables and are on the cut line.
- **Models:** starting models per agent and the strict zero-retention rule are in M-48 to M-51.

## 2. Environment facts

Same dev VM as Sprint 1 (no Docker, 4 CPU, about 9.5 GB RAM shared with the ERP, two workers). Production is the Docker package of Sprint 1, not yet verified (Q1). The ERP test site is `site1.local`; the contracting app's v1 methods used here were read on 17 Nov 2026 in `contracting/api/external/` (`list_work_item_templates`, `list_item_options`, `get_tender_view`, `create_work_item_template_draft`, `create_work_item_template`, `create_resource_item`, `add_boq_lines`, `update_tender_boq_quantities`, `create_revised_version`). All run as the calling user. Methods are called as `contracting.contracting.api.external.v1.<name>`.

## 3. Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI["Agent page · BOQ review and package screens<br/>question card · chat · Inventory tab"]
  end
  subgraph App["App server"]
    API["API"]
    ENG["Run engine<br/>pause · resume · versions · partial output"]
    PIPE["T6 pipeline<br/>child runs"]
    AG["Agents T1 · T2 · T3 · T5<br/>code-driven"]
    INT["Internal agents<br/>item retrieval · consistency · librarian · indexer"]
    CHAT["Tender chat<br/>model loop, no ERP write"]
    PROP["Proposals<br/>Push · Add all"]
    PR["Price reader<br/>read-only service account"]
    GW["LLM gateway<br/>chat + embeddings"]
  end
  subgraph Data
    PG[("PostgreSQL + pgvector<br/>runs · run_private · inventory")]
    RD[("Redis queue + events")]
  end
  subgraph External
    ERP["ERPNext + contracting v1 API"]
    OR["OpenRouter, zero retention"]
  end
  UI -->|"REST · SSE"| API
  API -->|"enqueue run · resume · continue"| RD
  RD --> ENG
  ENG --> PIPE --> AG
  AG --> INT
  CHAT -->|"start_agent as the user"| ENG
  AG -->|"model calls"| GW
  INT -->|"model + embeddings"| GW
  GW --> OR
  AG -->|"reads as the user"| ERP
  AG -->|"price reads only"| PR --> ERP
  AG -->|"proposals"| PROP
  PROP -->|"approved writes"| ERP
  INT -->|"vector search"| PG
  ENG --> PG
  PROP --> PG
  classDef changed fill:#fde7c8,stroke:#b3812f
  classDef ext fill:#e6e6e6,stroke:#888
  class ENG,PIPE,AG,PROP,API,INT,CHAT,PR changed
  class ERP,OR ext
```

**Read path:** agents read templates, items, UOMs and the Tender through `ErpGateway.read_method` and `get_list` with per-agent allowlists, as the signed-in user; **price reads (T5) are the one exception and go through the read-only service account (D26)**. **Write path:** agent tools create proposals only; the executor runs them after the engineer approves, in package order.

## 4. Critical flows

### 4.1 BOQ to package

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as API
  participant W as Worker
  participant E as ERP
  U->>A: upload BOQ, choose Tender, start T6
  A->>W: enqueue execute_run
  W->>W: child run T1 · parse in code, model for unclear rows
  alt a unit has no UOM match
    W-->>U: question with options (awaiting_input)
    U->>A: answer
    A->>W: enqueue resume_run
  end
  W->>E: read templates and items as the user
  W->>W: child runs T2 · T3 · T5, results into the package output v1
  W-->>U: review package
  U->>A: edit rows or chat a correction
  A->>W: continue_run, output v2, proposals of v1 superseded
  U->>A: Push approved templates · confirm the list
  A->>E: resource items, then templates, each its own proposal (M-33, M-36)
  U->>A: Add all to Tender · confirm
  A->>E: one add_boq_lines call, a proposal (M-36)
  alt one write fails
    A-->>U: report what ran and what did not, stop
  end
```

### 4.2 Question and correction

As in doc 03 §5.4. Added here: the saved state is the SDK input list in `runs.state`; a question expires after `question.expiry_hours` and the run becomes `failed` with the plain message "No answer within 24 hours"; only the run's owner can answer or correct.

### 4.3 Package approval with references

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as API
  participant D as PostgreSQL
  participant E as ERP
  U->>A: approve package of run R
  A->>D: list proposals of R by position
  loop each proposal in order
    A->>D: claim pending to executing, atomic
    A->>A: resolve $ref from earlier results
    A->>E: call_method as the user
    alt ERP refuses
      A->>D: mark failed, leave the rest pending
      A-->>U: stop with the ERP message
    else ok
      A->>D: executed with result name
    end
  end
```

### 4.4 T2 per-item breakdown loop (as built)

```mermaid
sequenceDiagram
  participant U as Browser
  participant T as T2 (code-driven)
  participant L as Librarian
  participant R as Item retrieval
  participant C as Consistency reviewer
  participant E as ERP (as the user)
  T->>E: read templates, match by code
  T->>T: titles first (T3 rules), publish partial
  loop each item with no template
    T-->>U: question "style" (self / subcontract / for all remaining)
    U->>T: answer, run replays from memo
    T->>E: closest templates of the same style (examples)
    T->>L: company references for the item
    T->>T: one model call (temperature 0, BOQ unit given): analysis, then lines with unit and basis; publish partial
  end
  T->>R: model-written search words, ERP search, model judges by number
  R-->>T: suggestion (item stays empty until the engineer accepts)
  T->>C: groups of similar items, model proposes fixes, code verifies
  C-->>T: changes listed with reasons, original kept for Undo
  T-->>U: final output
```

Every finished item is kept in the run memo, so each question's replay costs nothing; a model's pick counts only if code confirms it is a real candidate.

## 5. Data model changes (migrations 0003 to 0006)

| Table or column | Change | Rule |
| --- | --- | --- |
| `run_questions` (new) | `run_id`, `seq`, `question` (P), `options` (P: label and value), `allow_free_text`, `status` open/answered/expired, `answer` (P), `answered_at`, `expires_at` | One open question per run at a time |
| `run_messages` (new) | `run_id`, `role` user/agent, `kind` message/correction/question/answer, `content` (P), `output_version` | Corrections are also copied to `feedback` |
| `run_outputs` (new) | `run_id`, `version`, `output` (P), `reason` first/correction/answer/edit | Unique (run_id, version); `runs.output` mirrors the latest |
| `proposed_actions.status` | Add `superseded` to the enum | Set when a newer output version replaces it |
| `proposed_actions.package_run_id`, `position` | New nullable columns | Execution order within a package |
| `proposed_actions.depends_on` | New nullable fk | A `$ref` target; the executor refuses a proposal whose dependency did not execute |
| `settings` | Keys `question.expiry_hours` (24), `pricing.sources`, `pricing.max_age_days`, `pricing.pick`, `pricing.scope` | Defaults (M-41): `pricing.sources` = invoices, orders, quotations, plus subcontractor contracts as a reference; `pricing.max_age_days` = 60; `pick` = average (engineer can change per line, M-44); the exchange rate is today's, confirmed by the engineer; `scope` = company-wide (M-45) |
| `runs` | No change (`parent_run_id`, `state` exist) | `state` is confidential and purged with payloads |
| `price_lists`, `price_list_items` | **Not built.** Replaced by the Inventory (`inventory_prices`, migration 0005, below): a price list is one document type (M-70) | |
| `run_files` | No schema change | A child gets its own rows with the parent's `storage_path`; purge deletes by run folder, so the parent's purge removes the file |

**Migration 0004:** `run_private` (run id, key, JSONB data; unique per run and key): the documents behind each price (source, document, date, supplier, individual prices). No API, event stream, export or log reads it; the retention purge deletes it (M-57).

**Migration 0005 (extension `vector`):**

| Table | Columns | Rule |
| --- | --- | --- |
| `inventory_documents` | department, uploader, `doc_type` (price_list, project_breakdown, rate_analysis, specification, supplier_quotation, other, approved_breakdown), title, notes (supplier, project, date), file path, `source` (upload or run), `status` (queued, indexing, ready, failed, disabled), chunk count, error, `index_model` | Business data, kept until deleted by the uploader or an admin; not touched by the payload purge |
| `inventory_chunks` | document, seq, text, `embedding vector(1536)`, model | hnsw cosine index; department filter through the document |
| `inventory_prices` | document, item name, unit, rate, currency, supplier, list date, `embedding vector(1536)` | Parsed price-list rows; rows that fail are counted, never guessed |

**Migration 0006 (learning, M-77, M-85):**

| Table | Columns | Rule |
| --- | --- | --- |
| `learning_events` | department, run (set null on delete), user, agent slug, item no, `kind` (edit, approve, reject, item_chosen, style_answer, push), `key` (normalised text), `data` JSONB | Write-only in Part A. Not a payload column: it is not purged with payloads (learning needs it); Part C adds its own rule, `retention.learning_days` (M-86). Holds item text, parts, units, quantities and the chosen ERP item only, never prices, suppliers or documents (M-57). Index (kind, key) and (run) |
| `learned_mappings` | department, `kind` (item_map, style, rule), `key`, `part`, `value`, `version`, `status` (proposed, approved, retired), source event, approved by/at | Unique (department, kind, key, part, version). **Created, not used yet** (Part C: reuse, rules, rollback) |
| `model_cache` | `cache_key` (unique), prompt version, model, `answer` (P), tokens, hits, last hit | **Created, not used yet** (Part B: repeat cache). The key includes prompt version and model |

New settings: `inventory.enabled`, `inventory.embedding_model` (default `openai/text-embedding-3-small`). No column for `hidden` (an attribute of the agent definition, excluded from the user's agent list) or for partial output (it is written to `runs.output` and announced by an `output.partial` event).

(P) = payload: purged after `retention.payload_days`. Indexes: `run_questions (run_id, status)`, `run_outputs (run_id, version)`, `proposed_actions (package_run_id, position)`.

## 6. Components (build order)

### C21 Migration 0003 and settings
Alembic migration for section 5; seed the new settings; extend purge to the new payload columns (`run_questions.question/options/answer`, `run_messages.content`, `run_outputs.output`, `runs.state`).

### C22 Run engine: pause, resume, continue, versions
- Split `runs.execute` into `_prepare` (load run, agent, session, files), `_run_model_loop` (the SDK call) and `_finish` (status, output, version). `execute` calls them in order; behaviour for existing agents does not change.
- New jobs `resume_run(run_id, enc_token)` and `continue_run(run_id, enc_token, message)`. Both load `runs.state`, append the user turn and call `_run_model_loop`; the cost cap is per turn (M-16).
- `ask_user(question, options, allow_free_text)` writes `run_questions`, publishes `question.asked`, and stops the loop (D18). The engine saves state and sets `awaiting_input`.
- Output validation and the one repair retry stay as in Sprint 1.
- A reaper rule: `awaiting_input` runs past `expires_at` become `failed` with the plain message.

### C23 Questions, chat and versions API
`POST /runs/{id}/answer`, `POST /runs/{id}/messages`, `GET /runs/{id}/versions`, `GET /runs/{id}/outputs/{version}`, `PATCH /runs/{id}/output` (edits, creates a version). Owner only; CSRF as everywhere. SSE adds `question.asked`, `message.created`, `output.version`.

### C24 Package proposals
`proposals.approve_package(db, user, sid, run_id)` per flow 4.3, built on `proposals.approve`. `$ref` resolution in the executor reads `result_name` of the `depends_on` proposal. Package state is derived: pending count, executed count, failed one. Superseding sets `status='superseded'` and clears the payload.

### C25 Child runs and the Tender pipeline
**As built:** `ctx.run_child(slug, fields, key, share_files)` and `ctx.ensure_child` (`services/runs.py`: `create_child`, `copy_files`, `ChildUnavailable`, `ChildError`). The child is a run of the same user with its own cost, audit and proposals, executed inline; its id is kept in the parent's memo, so a replay never starts it twice; a child's question appears on the parent and its answer goes back when the parent replays. The pipeline is `tender.boq_to_tender` (`orchestrator.py`, code only): T1, then T2 (`boq_run`), then T5 (`breakdown_run`); a step the user may not run is left out and named, a failed step stops the chain, cancel is honoured between steps, total budget one hour (`min_total_s`). It publishes its steps with the running child's run id so the page shows that run's items live. Usage can be grouped by package.

### C26 Tender tools (ports from contracting-hub)
`tender/boq_sheet.py` (find sheets and header, sections, sub-items, numbers; port of `boq_excel.py`), `tender/matching.py` (shortlist; port of `match_templates.py`), `tender/title_rules.py` (checks and cleanup; port of `template_summary.py` and `docs/template-rules.md`), `tender/item_map.py` (UOM and item mapping), `tender/erp_reads.py` (allowlisted reads). Pure functions with fixtures; no model calls inside them.

### C27 T1 parser agent and the golden-set runner
Agent per [tender-boq-parser.md](agents/tender-boq-parser.md). `python -m app.eval tender.boq_parser <golden dir>` runs the agent through the real engine as a test user and writes accuracy, cost and the model and prompt versions to a JSON report, which is also stored for the Audit page's Quality tab.

### C28 T3 summariser and the push actions
T3 per its spec, also callable by T2 as a helper for the title (M-34). The pusher (T4) is **not an agent**: it is two actions on the template results screen, **Push** (one template) and **Push approved** (all approved), each behind a confirmation that lists what will be created (M-33, M-36). It uses no model and creates **no Items**: a breakdown item with no ERP match blocks the push until the engineer enters an existing item code (M-38). A push creates the template with its breakdown at rate 0 (`create_work_item_template`, M-28/M-29), or a name-only template (`create_work_item_template_draft`) for a line with no breakdown, each as its own proposal executed after the confirmation. **Add all to Tender** is a separate confirmed action making one `add_boq_lines` call (M-36). Allowlisted write methods: `create_work_item_template_draft`, `create_work_item_template`, `add_boq_lines` (all names pass the deny pattern in `erp/policy.py`). `create_resource_item` is not used (M-38).

### C29 T2 breakdown engineer and T5 pricing
**T2** (`breakdown_engineer.py`, `breakdown.py`): match by code from the shortlist (C26); titles first (T3's `titles_for`); then per item with no template, the style question, the closest templates of that style as examples, the librarian's references, one model call (`_suggest_one`, temperature 0 through `ctx.run_json(..., temperature=0)`, given the BOQ unit), a partial publish; then item retrieval (C32) and the consistency review (C32). Prompt version `t2-8` (M-73, M-74): the answer is `LineSuggestion{row, analysis{trade, main_element, specification, unit, scope, method[]}, lines[{table, item_name, qty_per_unit, unit, basis}]}`, the analysis fields first so the model reasons before it lists; `unit` and `basis` are kept on `BreakdownLine` (both optional strings, empty for copied or added lines) and shown under the line in the editor; the analysis is not stored. `t2-8` passes the suggested unit to the retrieval judge (`Want.unit`) and each line's unit and basis to the consistency reviewer, whose `Fix` gained an optional `basis` written onto the line with an accepted quantity change. **T5** (`pricing_agent.py`, `pricing.py`, `services/price_reader.py`): purchase history, exchange rates and Approved contract prices through the price reader (D26), the age limit applies to contracts too (M-59), currency and unit conversion in code, **earlier Tenders' labour, equipment and subcontract rates (`_tender_rates`: `Tender` with the child tables `Tender Labor/Equipment/Subcontract Item`, source "Tender rate", flag "rate from an earlier Tender")**, price-list rows from the librarian (flag "price list", still counted when older than the limit with its own flag), the final rate recomputed on the server on every edit (`after_edit_run`); T5 writes nothing until the ERP method for Tender rates exists.

### C30 T6 orchestrator and the Tender chat
The pipeline is C25. **The chat** (`chat.py`, `api/chat.py`, M-64, M-65) is the department's orchestrator row `tender.orchestrator` with the tools `list_agents`, `start_agent` (checks department, enabled, the user's grant and required inputs, then creates the user's own run), `recent_runs`, `run_report` (status, summary and integer counts only, the user's own runs only) and `find_tenders` (name, project, status, version, last-changed; never amounts). It has no ERP write method; the API gathers the runnable agents and recent runs for the prompt; an empty answer is refused by the output format and retried once. Admin must enable it with a model; otherwise the tab says it is not switched on.

### C31 Frontend
The question card, chat panel and version selector on the agent page (mockup layout confirmed in M-16); the **BOQ review screen** (table with section groups, per-line match, breakdown, price and flags, a "needs attention" filter, inline edit, **per-line approval with a "select all without flags" action (M-52)**, jump to source; **for a proposed template, add, edit and remove breakdown lines with an ERP item picker backed by `list_item_options`, M-35**, with **Push** and **Push approved** buttons, M-33/M-34); package approval progress; **as added later:** the T6 package screen with one card per BOQ line (`package.tsx`, `line-card.tsx`), horizontal input bar and step-line to-do (`agent.tsx`), item cards with warnings that clear when fixed, Sent-to-ERP field, "Based on", consistency note with Undo, the Chat tab (`chat-panel.tsx`) and the Inventory tab (`inventory-panel.tsx`). Arabic and RTL throughout; on phones the table becomes cards. Large BOQs render in pages of 50 lines to stay responsive.

### C34 Internet price search and live progress
`price_search.py` (`tender.price_search`): input item name and optional unit (cleaned, 200 characters), one `ctx.run_json(..., extra_body={"plugins": [{"id": "web", "max_results": 5}]})` call through the gateway (zero retention still forced), at most 5 candidates (price, currency, unit, page link, date, note); code keeps only a positive price with an http(s) link; audit `web_search` with the candidate count only. `AgentContext.run_json` gained `extra_body`. Frontend: `WebSearch` in `pricing.tsx`, shown in every price cell the user may edit. **Live progress:** T5 publishes the prices decided so far (every item up to 100 items, then every 20); T1 publishes "Reading pages: k of n" while scanned pages are read; the Inventory indexer reads a scanned PDF page by page with its model (`_read_scan`, text kept per page in the run memo). **Health:** `health.pricing_reader_status` (only when T5 is switched on) adds the check `pricing_reader` and alert to the admin Health page.

### C32 Internal agents: item retrieval and consistency review
`item_rag.py`: for items the code could not settle, a model writes short search words (batches of 15), `LiveRetriever` searches the ERP as the user under the part's Item Group rule, ranks by name closeness and hit count, a model judges by candidate number and may ask one refinement, and code accepts only a real candidate; the result is `BreakdownLine.suggestion`, `item` stays empty until the engineer clicks Accept (M-38, M-63). `consistency.py`: groups similar items, a model proposes fixes, code verifies and applies them (bounded changes), each listed with its reason, the original kept for Undo (M-69). Both are memoized in the run memo and audited with counts only.

### C35 Learning events (Part A of M-77/M-85)
`services/learning.py` records what engineers do; it only writes `learning_events`. Hooks: the output edit (`PATCH /runs/{id}/output`, `api/runs.py`) records, per BOQ item, an `edit` diff (title, style, lines added, removed, changed with only part, item, item label, quantity, unit, basis), an `approve` for a newly approved item and an `item_chosen` for each ERP item set on a line (key `<part>|<normalised name the agent suggested>`, with whether the engineer accepted the agent's suggestion); single approval and rejection of a proposal (`api/proposals.py`); executed Push and Add proposals with the final breakdown (`_learn_from_push`); the style answer in T2 (`record_in_run`, once per run and item so a replay does not duplicate it). Every `record*` runs in a savepoint and never raises, so the engineer's action cannot fail because recording failed. Line pairing for the diff: by part and normalised name first, then by part and position.

### C33 Inventory, indexer and librarian
`services/inventory.py` (chunking, text extraction, price-column guess and row parsing, vector search, precedents), `api/inventory.py`, hidden agent `tender.indexer` (extract, chunk, embed through `ctx.embed` and the gateway, store; embedding vectors are summarised in `llm_calls`), `librarian.py` (queries by model, embeddings, vector search, judge by number, pack from the original text; `price_rows` for T5), `llm/client.embed`. Scans are marked "not indexed". Precedents: after a confirmed push, each executed template becomes an `approved_breakdown` document, once (`record_precedents`). The Inventory switch and embedding model are settings; the admin must also enable the indexer agent with a connection and model.

## 7. API surface (new or changed)

| Method and path | Purpose | Who |
| --- | --- | --- |
| `POST /api/v1/runs/{id}/answer` | Answer an open question | Run owner |
| `POST /api/v1/runs/{id}/messages` | Chat message or correction | Run owner |
| `GET /api/v1/runs/{id}/versions`, `/outputs/{v}` | Read versions | Run owner |
| `PATCH /api/v1/runs/{id}/output` | Edit the package output (new version) | Run owner |
| `POST /api/v1/runs/{id}/package/approve` | Approve the package in order | Run owner with Approve |
| `PATCH /api/v1/proposals/{id}` | Edit a pending proposal's declared fields | Proposal owner |
| `POST /api/v1/runs/{id}/push/preview`, `/push` | What Push would create and its blockers; Push with `confirmed: true` | Run owner with Approve |
| `POST /api/v1/runs/{id}/tender/add/preview`, `/tender/add` | Add all to Tender (one `add_boq_lines` proposal) | Run owner with Approve |
| `GET /api/v1/erp/items?search=`, `/erp/items/{code}` | ERP item picker (read only, as the user, rate limited) | Signed-in user |
| `GET /api/v1/runs?department=` | Department Runs tab (own runs; admin all; child runs hidden) | Signed-in user |
| `POST /api/v1/departments/{slug}/chat`, `GET /conversations`, `/conversations/{id}` | Department chat message (optional file) and history | Department member |
| `POST/GET /api/v1/departments/{slug}/inventory` | Upload (file, type, title, notes) and list Inventory documents | Department member |
| `GET/PATCH/DELETE /api/v1/inventory/{id}`, `POST /inventory/{id}/reindex` | Read, change (title, type, notes, turn off), delete, reindex | Members read; uploader or admin changes |
| `POST /api/v1/agents/tender.price_search/runs` | Internet price search for one item (form: `item`, `uom`) | Granted user |
| `GET /api/v1/admin/health` | Gains the check `pricing_reader` and its alert | Admin |
| `GET /api/v1/admin/usage`, `/admin/usage/tasks` | Usage per agent, model and task, with time per run | Admin |
| `GET /api/v1/runs/{id}` | Gains `questions`, `messages`, `version`, `children`, `package`, partial output while running | Run owner |

## 8. Security and privacy

- **Authorisation** is unchanged: owner-only answers, corrections, edits and approvals; a child run can never be started for an agent the user cannot run; checked again inside the pipeline.
- **New write methods** are listed in the agent definitions' allowlists and in `policy`; the deny pattern still blocks `submit`, `cancel`, `delete`.
- **Prompt injection:** BOQ text is passed inside the untrusted-document tags; tools that read the ERP take only identifiers the code derived; no tool sends data to a free-form destination.
- **Data to third parties:** only the BOQ rows or page images a step needs, template and item names, and (for the librarian and indexer) Inventory text and queries, to the zero-retention provider through the one gateway (embeddings included: caps, usage and the call log apply; vectors are summarised in the log). Prices and suppliers never go to a model, except that a price-list row's item name, unit and rate are read by the indexer's column-mapping step when the engineer uploads that list. **Open (S21): zero retention for the embedding model is not yet verified.**
- **Price access (D26):** the service account reads only; `policy.check_write` refuses every write for it; its session id is kept encrypted in Redis; the documents behind a rate are in `run_private`, never in an output, event, export or log (leak tests search every output, version, state, tool call, audit and model-call row).
- **Internet search:** only the generic item name and unit are sent (the model prompt holds no project, Tender, supplier or quantity); the request keeps zero retention; results are shown as web references and are never a price until the engineer chooses one; no ERP call at all.
- **Chat:** no ERP write method; `find_tenders` returns no amounts; `run_report` returns no price, supplier or document; only the user's own runs.
- **Inventory:** department members read, only the uploader or an admin changes or deletes, another department's documents answer 404; documents are reference context, not memory (invariant 7).
- **Retention:** the new payload columns follow `retention.payload_days`; questions and chat are metadata only after purge.

| Threat | Mitigation |
| --- | --- |
| A BOQ line tells the model to approve or write | Models have no write tools; proposals come from code |
| A tampered `$ref` | The reference must point to a proposal of the same package that executed; otherwise refused |
| Double approval of a package | Per-proposal atomic claim; a second click finds nothing pending |
| A stale package after a correction | Superseded proposals cannot be approved |
| Runaway cost on a 500-line BOQ | Per-turn cap, batching, monthly budgets, budget block ends the step; retrieval capped at 60 items, two rounds |
| A model invents an ERP Item or an Inventory source | Code accepts only a number that is a real retrieved candidate; the item stays empty until the engineer clicks Accept |
| A poisoned Inventory document tells an agent what to do | Retrieved text is passed inside the untrusted-document tags and only fills a prompt section; no model has a write tool |
| An engineer reads another team's supplier prices | Final rate only; documents stay in `run_private` |

## 9. Observability

Existing logs, usage, audit and health apply. Added: audit events `question_asked`, `question_answered`, `output_version`, `package_approved`, `package_stopped`, `proposal_edited`; Usage grouped by parent run; audit `item_retrieval`, `inventory_retrieval`, `price_lookup`, consistency counts (counts only); the embedding calls in `llm_calls`; Usage per agent, model and task with time per run; golden-set reports stored with model and prompt versions; health banner unchanged. Nothing from BOQ content is logged.

## 10. Test plan

| DoD item or FR | Test | Level |
| --- | --- | --- |
| Learning events (LRN-01, M-77) | `tests/test_learning.py`: diff of titles, lines, approvals and chosen items; no extra line fields (no prices); an edit records edit, approve and item_chosen; a save without changes records nothing; style answer once across replays; rejection note; push events once; a recording failure never breaks the save | Unit + integration |
| Pause and resume (AGT-11) | `ask_user` stops the loop, state saved, answer resumes, expired question fails the run, only the owner answers | Unit and integration with a fake model |
| Versions and corrections (AGT-12, 13) | Correction creates v2, v1 proposals `superseded`, v1 readable, feedback row written, cap per turn | Unit |
| Package approval (APR-06) | Order respected, `$ref` resolved, first failure stops, rerun skips executed, double click once | Unit with respx on the ERP |
| Edit before approve (AGT-08) | Package edit makes a version; proposal patch limited to declared fields and re-validated | Unit |
| Child runs and orchestrator (ORC-01) | Own cost, audit, proposals; no ERP access by the orchestrator; user without a grant gets those steps left out | Unit |
| T1 | Sample workbook parses to the hub's line list; numbers equal cells (property test); unit without UOM asks; scan path with a fake vision model | Unit and golden set |
| T2 | Match never outside the shortlist; unit disagreement flagged; library read failure; the suggestion call gets the BOQ unit and temperature 0, and unit and basis reach the breakdown line (M-73); the judge prompt carries the suggested unit, the consistency prompt each line's unit and basis, and a quantity fix its new basis (M-74) | Unit and golden set |
| T3 | Hard checks (numbers, length, no new words) block approval | Unit |
| T4 | Zero ERP writes before approval; idempotent rerun; no stock item created | Unit with respx |
| T5 | Rate equals the cited document; no model-produced price; flags | Unit |
| T6 | Full chain with fake models on the sample BOQ | Integration |
| Accuracy ≥ 95% | Golden-set runner, report stored | Eval |
| Arabic, RTL, phone | Vitest key parity and component tests; browser smoke on the review screen at desktop and phone width | Unit and UI smoke |
| No write without approval, every agent | Parametrised test over every agent definition; zero-POST tests per agent | Unit |
| Price secrecy (M-57) | Leak test: no supplier, document or price marker in any output, version, state, tool call, audit or model-call row; reader refuses writes | Unit |
| Retrieval (M-63) | A judged item is a suggestion only; an invented number is rejected; one refinement at most; replay costs nothing; `item` stays empty | Unit with a fake model |
| Consistency (M-69) | Grouping rules and caps, fix verification, original kept for Undo, no review without similar items, replay does not ask again | Unit |
| Inventory and librarian (M-70) | Chunking, price-column parsing, indexing through the gateway, cosine order, department and type filter, permissions, scans marked not indexed, pack size cap, sources are real documents | Unit with a fake embedding endpoint |
| Precedents | Created only from an executed push, once, never when Inventory is off | Unit |
| Price sources (M-72) | Tender rates within the age limit are used, older ones are not; leak test over the output; internet search sends only item and unit, keeps the web plugin and zero retention, drops candidates with no positive price or http(s) link, writes nothing to the ERP, audit counts only | Unit |
| Live progress and scans | T5 and T1 partials without documents; a scanned PDF is read per page and indexed | Unit |
| Health | Reader check only when T5 is on: not configured, ok, login failed | Unit |
| Chat (M-64, M-65) | Starts only runnable agents, no price or supplier in `run_report`, no amounts from `find_tenders`, empty answer retried | Unit |
| Pipeline (T6) | Chain inputs, file copy, left-out and failed steps, no ERP method, live package while T2 runs | Integration with fake children |
| Live progress (M-67) | Item 1 visible while item 2 is asked; replay does not redo finished items | Unit |

**Status at the last full run (Nov 18, 2026): backend 331 and frontend 94 tests passing.** Not covered by tests: live model quality (retrieval, consistency, style), the browser (desktop, phone, Arabic), the real pricing reader account.

## 11. Rollout and rollback

Deploy on the dev VM with `cw.sh restart`; migrations 0003 to 0005 are forward-only and additive (0005 needs the `vector` extension, so **production Postgres must use the `pgvector/pgvector:pg16` image**, already in `deploy/docker-compose.yml`). Tender agents are created disabled by the registry; the admin enables them and grants the Tender users after the golden-set report is reviewed. **Also to switch on by the admin:** the chat (`tender.orchestrator`) and the Inventory indexer (`tender.indexer`), each with a connection and model, and Inventory in Settings; the pricing reader account in `.env`. Rollback: disable the agents; no ERP schema change is part of Sprint 2 (any new contracting method for Q17 or Q18 would be a separate, reviewed ERP change).

## 12. Staging checks

| ID | Check | If different |
| --- | --- | --- |
| S11 | `openai-agents` 0.24.0: `tool_use_behavior` with `stop_at_tool_names` stops the run at `ask_user`, and `result.to_input_list()` plus a new user turn continues it, including image content | Use a custom stop (the tool raises a pause exception caught by the engine) and store the input list ourselves |
| S12 | A user with only Tender permissions can call the v1 read methods and `create_work_item_template_draft` and `create_work_item_template` on `site1.local` (then cancel or delete the test records by hand) | Grant roles to the test user; record the minimum roles in the install guide |
| S13 | `add_boq_lines` works for that user on a test Tender and reports `missing` for unknown templates | Adjust the pipeline order or permissions |
| S14 | The ERP UOM list and a unit synonym table cover the units in the sample BOQ | Extend the table; unknown units stay a question |
| S15 | The ported parser reproduces the hub's result on the sample workbook (72 numbered lines) | Fix the port before any model work |
| S16 | A zero-retention vision model reads a scanned BOQ page well enough (Q21) | Choose another model or accept lower scan accuracy and say so |
| S17 | `runs.state` for a 20-page scan stays under a size that is practical in JSONB | Store page images by file reference, not inline |
| S18 to S20 | **Done** (Nov 17, 2026, section 16): purchase reads with the Purchase User role, `add_boq_lines` and `get_doc` on templates, the price reader | — |
| S21 | **Pass (Nov 18, 2026):** `openai/text-embedding-3-small` through OpenRouter with `zdr: true` and `data_collection: deny` returned 1536 numbers (served by Azure); the same body shape with the `web` plugin on the pricing model also returned a cited answer. Still to check on the production host: the `vector` extension in the production Postgres | Choose another provider or model, or keep Inventory off |
| Status | **Open: S14, S16 (partly: Nuqta spike only), S17, and the production `vector` extension.** Live runs need a test-user password or Tarek's own run | |

## 13. Risks

| Risk | Status and mitigation |
| --- | --- |
| Learning events keep item text and quantities outside the payload purge | Accepted (learning needs them); they hold no prices, suppliers or documents (M-57), checked by a test; decided (M-86): setting `retention.learning_days` (365), the daily purge deletes older events that never became a learned mapping or rule, built in Part C |
| Too much for one week | **Happened and was absorbed:** all of days 2 to 5 plus unplanned scope (style, consistency, Inventory) were built on one calendar day; none of it ran live. Scope is Tarek's decision (M-19) |
| SDK stop and resume does not behave as assumed | Closed (S11 pass); code-driven agents replay from memo instead |
| Ported code carries hidden bugs | Tests from the hub's fixtures; S15 passed |
| Real BOQs are messier than the sample | Golden set is one BOQ with no engineer-approved result; the unparsed rows list is shown, never hidden |
| Template library pollution | Reuse-before-create, hard title checks, creation only after approval; precedents only from approved pushes |
| Long BOQ in a long run | Batching, live per-item progress, memo so replays cost nothing; budgets (the pipeline gets one hour) |
| **Model quality is unmeasured** | Retrieval hit rate, consistency fixes, style leaning, Inventory relevance and cost per line have not been run on real BOQs; first live run and golden set will tell (Q25) |
| **Service account reads all purchasing and contract data** | Accepted (M-58); read-only, policy refuses writes, final rate only; rotate it; the dev account still doubles as an engineer account and must be replaced |
| **Embeddings and zero retention** | Verified on the dev connection (S21); production host and its provider choice still to confirm |
| pgvector in production | Compose updated; the Docker package itself is untested (Q1) |
| Poor Arabic retrieval | Unmeasured; bilingual queries and the judge step reduce it; scans are not indexed |
| **Breakdown quantities are the model's own (M-73)** | Each line now shows its basis so the engineer can check it; norms per trade, a code validator and breakdown scoring on the golden set are the planned next step |
| Most breakdown items still need an item code | Retrieval suggests, the engineer accepts; an item synonym list is an option after the golden set |

## 14. Work breakdown (days 2–5)

As planned, with what actually happened (the estimates were not validated and were far exceeded in speed, not in verification):

| Day | Planned | Built |
| --- | --- | --- |
| 1 | Documents 04, 05, agent specs; M-19..M-21 | Done |
| 2 | S11, S12, S15; migration 0003; engine split, pause and resume; answer API; question card; parser port; T1; golden-set runner | Done; T1 live check passed |
| 3 | Versions and chat; package proposals; T3; Push; start T2 | Done (Push replaced T4, M-33); T1 text PDF by another session |
| 4 | T2; T5 read-and-show; child runs; review screen | Done; price reader, final-rate-only, `run_private` (migration 0004) added; scans path by another session |
| 5 | T6 pipeline and chat; golden-set run; hardening; user guide | Pipeline, package screen, pipeline golden-set runner, user guide en and ar, **chat** done; **live run and report not done** |
| Added (Nov 18) | — | Closeout (M-72): internet price search, earlier-Tender rates for labour/equipment/subcontract, live progress in T5 and T1 scans, scanned PDFs in the Inventory, reader health check |
| Added | — | Item retrieval (M-63), chat lookup (M-65), breakdown style per item and live progress (M-66, M-67), fixes unlock Push and sent field (M-68), consistency reviewer (M-69), Inventory, librarian, precedents and price lists (M-70, migration 0005) |

**Cut line, as it stands:** nothing on the original cut line was dropped except the **Subcontractor Contract per-Item reference** where the ERP method is missing and the **separate `price_lists` tables** (replaced by the Inventory). Internet price search is now built (M-72). Items that must not be dropped (pause and resume, package approval, versions, T1, T3, T2 matching, the golden-set report): all built except the **golden-set report on real BOQs**, which needs Tarek's BOQs and a live run.

## 15. Next actions

- [ ] **Claude or Tarek:** the first live run of BOQ to Tender as a test user (needs the `cw-test` password) and the golden-set report; first cost per line (Q25).
- [ ] **Tarek:** golden-set BOQs with engineer-approved results (Q20); click through the review, package, chat, Inventory and price-search screens on desktop, phone and in Arabic.
- [ ] **ERP admin:** create the read-only pricing reader and remove Purchase User from `cw-test`; read access to UOM; `update_tender_resource_rates` ([spec](erp/01-update-tender-resource-rates.md)).
- [ ] **Admin (in the app):** enable `tender.orchestrator`, `tender.indexer` (a model that can read images if scans will be indexed) and `tender.price_search`, grant them, and switch Inventory on.
- [ ] **Open decision:** the Subcontractor Contract rate per resource Item (needs an ERP read method).

## 16. Build notes and staging results (updated during the sprint)

### Staging results, Sprint 2 day 2 (Nov 17, 2026)

| ID | Result |
| --- | --- |
| S11 | **Pass.** With `openai-agents` 0.24.0 a tool named in `tool_use_behavior={"stop_at_tool_names": [...]}` stops the run after the tool returns, also when the agent has a structured `output_type` (the final output is then the tool's text, so the engine checks for a pending question before validating output). `result.to_input_list()` is JSON-serialisable, keeps image parts, and plus a new user turn continues the run. Tested offline with the model HTTP calls mocked. Image size in `runs.state` (S17) is still unmeasured. |
| S12 | **Pass, with one difference.** A user with `Projects User` and `Tender Engineer Civil` can call `list_work_item_templates`, `list_item_options`, `list_tenders` and create a template with `create_work_item_template_draft` and with `create_work_item_template` at rate 0, and get the expected replies. **The ERP `UOM` list is not readable by that role (403).** Creating a template also creates an Item named `WI-<template name>` in the ERP. The test records were deleted. The disposable test user `cw-test@friends.test` now also has the Tender Engineer Civil role and a new password (kept only in the session scratchpad). |
| S15 | **Pass.** The ported parser reads the real sample workbook (sheet BOQ) into **83 lines whose item numbers equal the 83 keys of the hub's two saved model runs exactly**, with the two price columns found and ignored and `3.1.ب`, `3.1.ج`, `3.1.د` as separate lines with the parent text. |

### Built on day 2

- **Migration 0003** (applied on the dev database) and models: `run_questions` (with `key` and `answer_value`), `run_messages`, `run_outputs`, proposal `superseded` status, `package_run_id`, `position`, `depends_on`; settings `question.expiry_hours`, `pricing.*`, `ods` upload type; the purge clears the new payload columns.
- **Engine** (`services/runs.py`): split into `_prepare`, `_run_model_loop`, `_finish`, with `resume` and `resume_run`. `ask_user` tool (agents with `can_ask`), `POST /runs/{id}/answer`, expiry of unanswered questions (reaper cron), snapshot carries `question` and `questions`. Bug found by the tests and fixed: step numbers restart on resume and collided.
- **Code-driven agents:** an agent with `code_driven = True` implements `run_code(ctx)`; a question uses `ctx.ask_keyed(key, ...)`, which pauses the run, and the run **replays** from the start after the answer, finding its earlier answers by key. No saved model state is needed, and no file is flattened for a model.
- **Parser port:** `agents/departments/tender/` (`sheets.py` reads XLSX, XLS, ODS and CSV; `boq_sheet.py`; `uom.py`; `text.py`). Bug found in the hub's code and fixed: a numeric cell `1.0` was read as 10 because the text normaliser turns a dot into a space.
- **T1 BOQ parser** (`tender.boq_parser`): spreadsheets by code, **no model call and no cost**; asks which sheet when several look like a BOQ, and one question per distinct unit with no ERP match. PDFs and scans return a plain "not available yet" message.
- **Frontend:** `QuestionCard`, answered-question history, and the `BoqResult` table (warnings, units, lines with their cells and parent text, skipped rows).
- **Golden-set runner** `python -m app.eval tender.boq_parser <folder> [--baseline]`; today's only baseline is the parser's own result on the hub sample, labelled as not engineer-approved.
- **Tests:** backend 178 (from 135), frontend 44 (from 35). Live check as the test user against the real ERP and the sample workbook: 83 lines, 2 questions answered, 7 seconds, cost $0.

### Differences from the design above

- **Unit list (C26):** the UOM list is not readable by Tender roles (S12), so T1 builds its list of known ERP units from the `uom` values of the ERP's own templates (paged, up to 3,000 templates). A unit the ERP has never used on a template is asked, never guessed. A permission for the Tender roles to read UOM (or a small read method) would give the complete list; this is for the ERP team to decide.
- **T1 uses no model for spreadsheets**, so the planned comparison of DeepSeek variants for T1 has nothing to compare yet; it moves to day 3 with the PDF and scan path, where the model reads pages.
- **Not done today:** PDF and scan reading, the model comparison, the browser check of the question card (the browser cannot reach this VM's localhost; components and the live API flow were tested instead).

### Built on day 3 (Nov 17, 2026)

- **Versions and chat (C22, C23):** every finished output is a row in `run_outputs` (`runs.output` mirrors the latest). `POST /runs/{id}/messages` sends a correction; the worker job `continue_run` continues the saved input list (kept in `runs.state` for agents with `can_correct`) and the answer becomes the next version. The correction is copied to `feedback` (verdict `incorrect`). When a new version is made, the old version's open proposals become `superseded`. `PATCH /runs/{id}/output` is the owner's own edit (validated against the output schema, new version). `GET /runs/{id}/versions` and `/outputs/{v}` read any version. The agent page has the chat panel and a version selector (older versions are read-only). Code-driven agents (T1, T2, T3) do not take chat corrections: the user edits the result instead.
- **Package approval (C24):** `approve_package` runs a run's package proposals in `position` order, resolves `"$ref:<proposal id>"` in a payload from the earlier proposal's result name, stops at the first failure, keeps the failed step's payload so it can be tried again, and skips what already executed. `POST /runs/{id}/package/approve`. Audit `package_approved` / `package_stopped`.
- **T3 `tender.item_summariser`:** ports of the hub's title checks (`title_rules.py`) and the rules file (`template_rules.md`; the pricing section 6 is left out of the prompt because it belongs to the breakdown, not to titles). It is a **code-driven agent that also calls the model** (`uses_model`, `ctx.run_json`): batches of 5, one retry in a batch and one alone with the failed checks named, then the line is shown as "cannot approve until fixed". A near-identical existing template becomes a question (reuse or new, M-31; at most 10 per run). `ctx.remember/recall` keeps the model drafts across a question so the replay does not pay again. Editing a title re-runs the checks (`after_edit`). Input: a T1 run id or pasted lines. Live check on the dev ERP: 3 lines, 11 to 15 s, $0.001 to $0.002, titles pass every check.
- **Push (T4 is not an agent, M-33/M-36):** `POST /runs/{id}/push/preview` lists what would be created and the blockers; `POST /runs/{id}/push` with `confirmed: true` makes one proposal per template (`create_work_item_template` with lines at rate 0, or the name-only `create_work_item_template_draft`) and runs the package. A line with a failing check, no unit, or a breakdown line with no ERP item code blocks the push (M-38; nothing is written). Already created templates are skipped, so a repeat creates nothing twice. Live: three templates pushed to `site1.local` as the test user and then deleted by hand with their `WI-` Items.
- **T2 `tender.breakdown_engineer` (matching only, no model):** port of the hub's template matcher (`matching.py`, without the rate/cost rules, since a client BOQ has no rates and templates no prices). When more than one different template fits (a different template within 0.15 of the best score) the agent asks which one (M-27); lines with no template are listed in `no_template` for T3. The breakdown suggestion (similar templates, then model knowledge, items always existing ERP Items) is day 4.
- **Frontend:** `RunChat`, `VersionPicker`, `TitleResult` (editable title, per-line approve, "Approve all without flags", save, Push per line and Push approved, each behind a confirmation dialog listing exactly what will be created), English and Arabic.
- **Tests:** backend 203 (from 178), frontend 53 (from 44).

### Differences from the design above (day 3)

- **Moved to day 4:** "Add all to Tender" (`add_boq_lines`) and **S13**: they need the Tender and the template per line together, which the review screen and T6 bring; no disposable Tender was created today. T1's PDF text layer, scans and the vision-model comparison also move (day 5, with the golden BOQs, S16/S17).
- **Package state in the run snapshot** (pending, executed, failed counts) is not added yet; the push response carries it.
- **Edit of a single pending proposal** (`PATCH /proposals/{id}`, D23, cut line) is not built.

### T1 text-layer PDF (built after day 3, by the PDF/scan session)

- **Done:** a PDF page with a text layer is read by code (`tender/pdf_tables.py`, no model, no cost). pdfium character boxes (loose boxes) are grouped into lines and cells; columns come from the header row (kept across pages, repeated headers dropped); a row is a block of description lines with the item number, unit and quantity beside it; rows that share one block (a numbered item with lettered sub-items) are split so each row's values sit in the middle of its own lines; drawn row borders end a row when the PDF has them. The rows become the same `Sheet` rows as a spreadsheet, so `parse_boq_sheet` (sections, sub-items, site works, price columns ignored, duplicate check) and the unit questions are reused unchanged. Each line carries `page` and `evidence.source = "page N"`.
- **Check on the real sample:** the sample workbook's BOQ sheet printed to PDF by LibreOffice (24 pages, Arabic right-to-left, 0.4 s): 83 lines, equal to the spreadsheet's 83, with every quantity and unit equal. Differences: 3 rows cut by a page break lose their item number (numbered by row and flagged), and the site-works section numbers are inferred differently because the work-category column is not printed.
- **Arabic details handled:** unit order (`3م` -> `م3`, `.م ط` -> `م.ط`), leading colon/slash/bracket artefacts, control characters, ordinal `أوال` (lam-alef swapped by the PDF's text mapping). Known, not corrected: pdfium returns lam-alef ligatures swapped in some PDFs (`االساسات` for `الاساسات`); numbers are not affected, descriptions are matched fuzzily downstream.
- **Scans:** a PDF with no text now says "no text layer (it is a scan)"; a mixed PDF reads its text pages and lists the others as `pages_not_read`. The scan step (OCR model orchestrated by DeepSeek, plan approved) is next.
- **Tests:** `tests/test_pdf_tables.py` (hand-built English PDFs and `tests/data/boq_ar.pdf`, an Arabic PDF printed by LibreOffice), and two engine tests in `test_boq_parser_agent.py`. Backend suite 223 passed.

### Staging results, Sprint 2 day 4 (Nov 17, 2026)

| ID | Result |
| --- | --- |
| S13 | **Pass.** As the test user on a disposable Tender: `add_boq_lines` added the line whose template exists, reported the unknown template in `missing`, refused a stale `modified` (`TimestampMismatchError`, which the platform shows as "changed since"), and skipped the number already on the Tender when repeated. `get_tender_view` gives `meta.modified` and `meta.can.add_boq`, which "Add all to Tender" uses as its guard. The test Tender was deleted by hand. |
| S18 | **Pass after the Purchase User role was given to the test user (Nov 17, 2026).** `GET /api/resource/<Purchase Invoice, Purchase Order, Supplier Quotation>` with the child's `rate` and `uom` as backtick fields and a filter on the child's `item_code` works and returns `rate` and `uom` under those names; Currency Exchange and `get_exchange_rate` are readable. Before the role was given, all four returned 403 and T5 showed a warning instead of "no history". Live T5 on three real items: prices found, **all from 2024, so all "old"** (correct: no recent price); orders with a rate of 0 are not prices (fixed); a currency is asked about only when a recent price needs it (fixed); a unit with no conversion to the Item's stock unit is flagged and left out. Subcontractor contracts and `list_subcontractor_contracts` are still 403 for this role. |
| S19 | **Pass.** A Tender role can read a Work Item Template V2 with `get_doc` (fields `item`, `qty_per_unit`, `rate` in the four tables). |

### Built on day 4 (Nov 17, 2026)

- **Child runs (C25):** `ctx.run_child(slug, fields)` starts a run of another agent for the same user (grant, enabled and configured checked in `runs.create_child`), runs it inline, and returns its output. The child has its own cost, audit and proposals; a question of the child is shown on the parent and its answer goes back to the child when the parent replays; the child's id is kept in the memo so a replay never starts it twice. Usage can be grouped by package. `ctx.run_json` accepts content parts (text and images) for the vision work of the T1 scan path, which another session builds.
- **T2, complete:** matching by code; a question when two templates fit (M-27); **the model chooses only from the shortlist** for lines the code could not settle (a number outside the shortlist is "none"); for a line with no template the **breakdown is copied from the closest template (score at least 0.2) and completed by the model** ("model knowledge – check"; tools and equipment considered, hand tools and consumables under materials, M-37, M-40); every item is **mapped to an existing ERP Item**: only a code or an identical name is taken, a close name is offered as an option to click (a live run showed that taking close names is wrong: "Water" matched "Chemical Water Treatment Kit"), and no match blocks the push (M-38, M-39); the title comes from T3's `titles_for` helper (M-34). Output: `lines` (matches), `templates` (proposed templates with breakdown, pushable by the same Push action), `material_gaps`. The write allowlist of the agent holds only what Push may call after confirmation; the agent itself writes nothing (zero-POST test).
- **T5 pricing (`tender.pricing`), read and show:** reads purchase history by code (Purchase Invoice, Purchase Order, Supplier Quotation, company-wide, submitted only, newest 10 per source), marks prices older than `pricing.max_age_days` as "old" references, converts currency at today's ERP rate **which the engineer confirms in a question**, converts units by the Item's own UOM factors or leaves the price out and flags it, default basis **average** with a per-line switch to last, lowest or a typed rate (the server recomputes the rate from the cited documents on every edit), flags (no history, no recent price, converted, spread), and for items with no history lets the model pick a **similar ERP Item from a shortlist** (the model sees item names only; prices stay by code). Nothing is written to the ERP.
- **Add all to Tender (M-36):** `POST /runs/{id}/tender/add/preview` and `/tender/add`: one `add_boq_lines` proposal for the ticked lines that have a template (matched, or created by an earlier Push) and a quantity, grouped under their sections, with the Tender's `modified` as a guard; the rest are listed as left out. The proposal keeps the ERP's `added`, `skipped` and `missing` in its preview.
- **Single-proposal edit (D23):** `PATCH /proposals/{id}` changes only fields the proposal declares in `preview.editable`; values stay non-empty strings; audit `proposal_edited`. The test agent's ToDo declares `description`.
- **Package state** (`package: {total, pending, executed, failed, superseded}`) is in the run snapshot and on the review screen.
- **ERP item picker API:** `GET /erp/items?search=` and `GET /erp/items/{code}` (read only, as the user, rate limited).
- **Frontend:** the **BOQ review screen** (lines with their template, alternatives to change a match, "needs attention" filter, pages of 50, per-line approval and "Approve all without flags", proposed templates with the **breakdown editor** (source label on every line, add/edit/remove in the four parts, item picker, nearest-items buttons, code field that accepts only existing items), one Save for all edits, Push approved, **Add all to Tender** dialog), the T5 price view (documents, old marks, basis switch, typed rate, CSV export, "nothing is written" note), package progress, English and Arabic.
- **Tests:** backend 240 (from 203), frontend 64 (from 53). Live on the dev ERP: T2 on four sample lines in 23 to 31 s for about $0.0005 to $0.002; T3 titles and breakdowns generated; T5 ran and reported the 403 as warnings.

### Differences from the design above (day 4)

- **T5 reads the Subcontractor Contract as a reference: not built.** The contract API exposes unit prices per BOQ line or template, not per resource Item, and the test role cannot read contracts (403), so there is nothing reliable to show per breakdown line. Needs an ERP decision (a read method that returns contract rates per Item). Internet search and price-list upload stay on the cut line (not built).
- **T2 and T3 both call the model for titles through `titles_for`** (a helper, not a child run), because T2 needs the titles in its own output; child runs are built and tested for T6 (day 5).
- **Not done (belongs to others or later):** T1's PDF/scan path (another session, Tarek's decision), T6 pipeline and chat, golden-set report, user guide (day 5).

### Pricing reader and final-rate-only (M-55, M-57, M-58; Nov 17, 2026)

- **Service account (exception to "act as the user").** T5 reads purchase history, exchange rates and Subcontractor Contract prices through `services/price_reader.py`: one dedicated, read-only ERP account configured by `CW_PRICING_ERP_USER` / `CW_PRICING_ERP_PASSWORD` (documented in `deploy/.env.example`, `INSTALL.md`, compose). Only that module builds an `ErpGateway` with `Caller.PRICE_READER`; every write is refused for that caller by `policy.check_write` (tests enforce both). Its session id is kept encrypted in Redis, replaced by a new login once when it is lost. Not configured: the run fails with a plain message. **Risk accepted by Tarek:** the platform now holds a credential that can read all purchasing and contract data, and the ERP's audit shows the service account for these reads; rotate it like any key. The platform's own audit event `price_lookup` records counts only.
- **No price detail reaches a user.** The documents behind a rate (source, document, date, supplier, each price) are stored in the new table `run_private` (migration 0004), which no API, event stream, export or log reads, and which the retention purge deletes. `runs.output` and every output version hold only per item: rate, basis, document count, flags. The browser's basis switch is recomputed on the server from `run_private` (`after_edit_run`); a rate sent by the browser is not trusted unless the basis is "manual". A leak test searches the run snapshot, output versions, run list, database rows (output, state, versions, tool calls, audit, model calls) for supplier, document and price markers.
- **Contract prices (M-55):** for each template matched by T2 the newest Approved contract line's `unit_price` is the price of the subcontract part (basis "last", switchable to average or lowest); the pricing age limit applies to contract prices too (M-44, M-59): a contract older than the limit is not a price (no recent price). Reads use `/api/resource/Subcontractor Contract` with the line's template, price and unit as child fields.
- **Staging S20:** the reader login and reads were exercised against `site1.local` with the disposable test user standing in as the service account (it has Purchase User; contract reads are still 403 for it, so **contract prices are tested only against mocks** until the real read-only account exists). The user-visible result carried no `docs` field (checked live), and three `run_private` rows were written.
- **Differences:** a health-page check for the missing reader account is not built (the run reports it); the ERP method spec 02 is withdrawn.

### T1 scans and images (built after the text-PDF path)

- **Done:** pages with no text layer, and image files (JPEG, PNG, WEBP, TIFF), are read by a model that only transcribes (`tender/scan_reader.py`): one call per page, answer = rows with item no., description, unit, quantity text, a quote of the quantity cell and a confidence. The rows go through the same sheet parser as spreadsheets and text PDFs; mixed PDFs keep page order (text pages by code, scans by the model). **Code checks every quantity (M-26):** below `scan.min_confidence` (0.8), or the digits not found in the model's own quote, flags the line `needs_check` ("Check this quantity" on the review screen, reason in `problems`). An unreadable page is listed as `pages_not_read`; a page is remembered in the run (`ctx.remember`), so a question replay never pays twice (tested: one call).
- **Setting (in the app):** Admin > Agents > *Scan reading*: reader `vision_model` (default: the BOQ parser's own model, picked in the same screen, which now requires `vision` + `json_schema`) or `ocr_service` (an OCR server at `scan.ocr_url` reads the page, the agent's model, DeepSeek for now, turns the OCR text into rows and never sees the image), plus `scan.ocr_model` and `scan.min_confidence`. Stored in `settings`; validated; audited like other settings.
- **Spike: Nuqta-Arabic-OCR-4B (Apache-2.0, Q4_K_M GGUF 2.9 GB + 672 MB projector) on this VM (4 CPUs, llama.cpp built from source in `~/ocr-spike`, not part of the app):** on 4 pages of the sample BOQ printed to PDF (Arabic right-to-left, wrapped lines, م3, م.ط): **all 13 quantities and units correct**, tables returned as HTML, and it found the 2 item numbers the text layer lost at page breaks. **Speed: 165-197 s per page on CPU** (about 75 minutes for the 24-page sample): fine for a test, too slow for daily use; a GPU would bring it to seconds. Clean printed pages only: no real scans yet (Q20), so scan accuracy is not proven. DeepSeek vision on the same pages has **not** been run yet (it needs a run through the app with the dev connection).
- **Limits found:** a long run needs a longer agent time limit (Admin > Agents > Time limit per call; `asyncio.wait_for` wraps the whole step). OCR output sometimes writes `،` for `.` in units (`م،ط`); unit matching then asks once.
- **Tests:** backend 251 (scan tests with a fake model, replay, mixed pages, image, OCR reader with a fake OCR server, settings validation), frontend 65 (Scan reading card).

### To-do list for every agent (FR-AGT-10, M-60; Nov 17, 2026)

- **Cause:** `update_plan` was given only to model-loop agents; the four Tender agents are code-driven, so none of them showed a to-do list.
- **Built:** `AgentDefinition.plan_steps(ctx)` (default none) and `localized(ctx, pairs)`; `AgentContext.plan_start`, `plan_to(i)` (forward only, so a replay after a question never moves a finished item back), `plan_finish` and `plan_fallback`. The engine seeds the list before `run_code` and closes it when the output is ready; a paused or failed run keeps it as it stands. Each Tender agent declares its steps (see its spec) and calls `plan_to` at its stages.
- **Model-loop agents:** the preamble now says the first action is `update_plan` and no item may stay open; if the model still writes no list, the engine builds one from the run's steps, and open items are closed when the run ends.
- **Tests:** T1 keeps its list while waiting for a unit answer and ends with all four items done; a model run with no plan gets one; backend 252.

**UI restructure (Tarek, Nov 17).** The proposed templates are shown as **one card per work item**: title, BOQ text, unit, approve and Push at the top, then its breakdown in four sections (materials, labour, subcontract, equipment), each with its own lines, counts and "Add to …" picker. On the agent page the inputs sit in a **horizontal bar** at the top with the Run button at its end, and the agent's to-do list is a **horizontal step line with titles**; questions, the result and the chat follow below, full width.
- **Progress names the stage (same day):** for an agent with `plan_steps`, each to-do item is also the run's running step (`AgentContext._open_stage`, `stage_close`), replacing the single generic step; a paused run closes its stage normally, a failed one marks it failed. The Review card shows the running stage instead of only "working".

### Department Runs tab (Nov 17, 2026)

- The tab was a static placeholder (BRD §8 "department run history"). It now calls `GET /runs?department=<slug>` (new filter; returns `agent_name_en/ar`; child runs hidden; the last 50; a user sees their own runs, an admin all) and links each row to `/d/:dept/a/:agent?run=:id`. Tests: backend 253, frontend 67.

### T1 scans: a quantity on the amount row (Nov 17, 2026)

- **Found on a real 14-page scanned BOQ (run 01a1ea8c):** pages 11 and 12 print each item, a "which total in m3" row and an "only ... (amount in words)" row that holds the unit and figure. The model filed the figure under `total`, so items 6-10 had no quantity and were dropped as notes: only page 10's five lines showed, with no warning. Pages 1-5, 7-9, 13, 14 and page 6 hold no items (conditions, notes), so "not read" was right for them.
- **Fix:** `scan_reader._attach_amount_rows` gives a line with no quantity the first quantity found below it (a `total` or `note` row, before the next line or section), and flags the line ("the quantity was on the amount row below the item: check it"). The page prompt now says the figure belongs on the item's row. Test: `test_pdf_tables.py` (real rows). Re-run the BOQ to see all ten lines.

### Push feedback (Nov 17, 2026)

- **Found on run 01a1ea98 (item 3.2):** the push ran and the ERP refused it ("Item اعمال حفر is in Item Group 'ردم واحلال', not 'Labor' - Labor lines must use an item from the 'Labor' Item Group"); the proposal was `failed` on the server, but the page showed only a small outcome note below a long list, and the dialog said only "wait" while it ran.
- **Built:** each proposed template shows what the ERP did (waiting, creating, created with its name, or not created with the ERP's reason), read from the run's proposals so it survives a reload; the Push dialog shows a progress line while it runs and stays open with the ERP's reason if the ERP refuses. Run it again after fixing the line (a failed proposal is retried).
- **Item Group rule (M-61):** read from the ERP's Work Item Template V2 (its form queries and its check on save): materials must be stock items; labour needs Item Group `Labor`, subcontract `Subcontractors Items`, equipment `Equipment`. Built (`erp_reads.PART_GROUPS`, `fits_part`, `part_problem`): T2's item mapping searches each part with `item_groups` and keeps only fitting Items; the picker and the code field take `table` and offer or accept only fitting Items (a wrong one is refused with the reason); Push and its preview check every breakdown Item against the ERP first and block the template with the reason, before any write. Old runs are covered by the Push check. Tests: `test_push.py`, `test_erp_items.py`, `test_breakdown_engineer.py`.

### Day 5: the BOQ-to-Tender pipeline (Nov 17, 2026)

- **T6 is the agent `tender.boq_to_tender`** (not `tender.orchestrator`: that slug is already the department's chat row, kind "orchestrator", which stays for the chat). Code only, no model, no ERP method of its own (test). It runs T1 (the upload is **copied** into the child's folder, so a purge of one run never removes the other's file), T2 (`boq_run` = T1's run) and T5 (`breakdown_run` = T2's run) with `ctx.run_child`; T3's title rules already run inside T2. Output: steps with their child run ids and status (done, failed, left out, skipped), counts and warnings; no number is rewritten.
- **Rules:** a step the user may not run (`ChildUnavailable`) is left out and named; without T1 or T2 nothing else runs; T5 left out leaves the rest. A failed child stops the chain, earlier steps stay reachable (the parent completes with that step marked failed). Cancel takes effect between steps. Total budget of the run: 1 hour (`AgentDefinition.min_total_s`), also used by the reaper.
- **Screen:** "BOQ to Tender" is the first, highlighted card of the Tender tab. The package shows the step line, five counts and then **one list of cards, a card per BOQ line** (Tarek, Nov 17): the description read from the BOQ, the template (matched, or the proposed title) and the breakdown by part (materials, labour, subcontract, equipment) with each item's rate, basis and flags, plus the estimated cost per unit. The matching and pricing runs are merged on screen; Save writes each edit to the run it belongs to (templates and approvals to T2's run, rates and bases to T5's), so Push approved and Add all work on T2's run as before.
- **Golden-set runner for the whole chain:** `python -m app.eval tender.pipeline <folder> --user U --password-file F` drives the real server as a test user, auto-answers questions with the first option (counted), and writes cost per BOQ and per line, time, step status and, where an engineer-approved `*.expected.json` has `"templates"`, template accuracy. **Not yet run live**: the dev test user's password is not available to Claude (resetting it was refused), so the first cost per line (Q25) is still to be measured.
- **Tests:** `test_orchestrator.py` (chain inputs and file copy, left-out step, no parser, failed step, no ERP methods, budget), eval tests, `package.test.tsx` (steps, counts, failed step, Arabic). Backend 266, frontend 75.
- **Not done:** the Tender chat (optional, cut line), live run of the pipeline and the golden-set report, S14/S16/S17 measurements, browser check.

### T2 item retrieval (agentic RAG, Nov 17, 2026, M-63)

- **Built:** `item_rag.py`. For each model-suggested item that no code or identical name settled: (1) a model call (batches of 15) writes up to 4 short search words per item; (2) `LiveRetriever` runs them through `list_item_options` as the signed-in user (the part's Item Group rule applies), merges by code and ranks by name closeness (`item_map.closeness`) plus how many queries found each item, top 8; (3) a model call judges by candidate number, with a reason, or none, and may ask for **one** refinement search; (4) code accepts only a number that is a real retrieved candidate. The result is `BreakdownLine.suggestion {item, item_label, reason}`; `item` stays empty, so Push stays blocked until the engineer clicks **Accept** (M-38). `options` keeps the next nearest.
- **Bounds:** 60 items per run go to retrieval, two query/judge rounds at most per batch, results kept in the run memo (a replay costs nothing), audit event `item_retrieval` with counts only. A `Retriever` protocol allows a vector index later (open: pgvector, embeddings, sync job; the production Postgres image would need pgvector).
- **Tests:** `test_item_rag.py` (judged item is a suggestion, invented number rejected, one refinement round at most, found in round two, replay, cap, agent keeps `item` empty and audit has counts only); frontend Accept test. Backend 274, frontend 77.
- **Not measured yet:** the hit rate and extra cost on real BOQs (needs a live run as a test user).

### Tender chat (Nov 17, 2026, M-64)

- **Built:** `agents/departments/tender/chat.py` (`TenderChat`, kind orchestrator, `reads_files = False` so an attached file never enters the chat's prompt), `api/chat.py` (`POST /departments/{slug}/chat`, `GET /conversations`, `GET /conversations/{id}`), `runs.copy_files` (factored out of `create_child`), `chat_ready` on the department page, Admin Agents now lists the orchestrator rows (the admin picks the chat's model and cap), `components/chat-panel.tsx` in the Chat tab.
- **Flow:** a message stores the user's `Message` and creates a run of `tender.orchestrator` (conversation id on the run, last 20 messages as history, optional file). The model calls tools; `start_agent` checks the department, that the agent is on, the user's run grant and the required inputs, then creates the user's own run (conversation id set, file copied) and queues it with the user's token. The reply and the started runs are read back from the runs, so nothing is stored twice.
- **Safety:** no ERP methods; `run_report` only returns status, summary, the run's answer line and the pipeline's integer counts, and only for the user's own runs (leak test with price, supplier and document markers); no runnable agent or chat not switched on gives 409 and no model call.
- **Tests:** `test_chat.py` (8), `chat.test.tsx` (4). **Not run live:** the chat needs the orchestrator enabled with a model in Admin > Agents, and the `cw-test` password for a live run.

- **Chat fix (Nov 17, after Tarek tried it):** the chat answered "let me check" and never called a tool, and was asked about tenders it cannot see. Now the API puts the user's runnable agents and recent runs into the message (gathered by code), the instructions forbid "let me check" and say that ERP lookups (tenders, projects, items, prices) are not possible. Whether the chat should get a read-only tender lookup is a question for Tarek (the spec says no ERP tools).
- **Tender lookup and empty replies (Nov 17, M-65):** the chat got `find_tenders` (`list_tenders` as the user; only name, project, status, version and last-changed, never amounts; a test proves the model never sees them and that the user's own ERP session is used). A reply with an empty answer is now refused by the output format, so the engine asks the model once more, and the screen says "No answer came back" instead of showing nothing (it happened on the live chat: the run completed with an empty answer).

### Breakdown style (Nov 17, 2026, M-66)

- **T2 order changed:** for lines with no template, titles (T3) now run first, then the **style question** (`ask_keyed("style")`, options self / subcontract, or the optional `style` input), then copy, suggestions, item retrieval. The titles are memoized, so the replay after the answer does not pay for them again.
- **Enforcement:** `breakdown.apply_style` filters lines copied from a similar template and the model's suggestions (self drops subcontract lines; subcontract keeps one subcontract line and drops the rest); the suggest prompt carries the style rules (`t2-4`). Output has `style`; the review screen shows "Breakdown style". BOQ to Tender passes a given `style` to T2, otherwise T2's question reaches the package page; the chat passes it when the user says it.
- **Tests:** style asked once after the titles and before suggestions, replay without repeat model calls, self has no subcontract line, subcontract has exactly one and nothing else, given style (any wording) skips the question, no question without proposals; orchestrator passes the style; frontend note. Backend 291, frontend 83.

### Breakdown style per item, live progress (Nov 17, 2026, M-67)

- **Per item, not for all:** `style:<line no>` question for each item with no template (options self, subcontract, self for all remaining, subcontract for all remaining); a `style` form value applies to every item. `TitleLine.style` records it.
- **A lean, not a rule:** the hard filters (`apply_style`) are gone. `_breakdown_for` reads the closest existing templates (score >= SIMILAR/2, up to 5), keeps those built the same way (`style_of`: has a subcontract line or not) as examples in the prompt, copies the closest one if it is close enough, and the model completes it; one model call per item (`_suggest_one`, memoized per item).
- **Live:** `ctx.publish_partial(output)` writes the partial output to the run and publishes `output.partial`; T2 publishes after the titles and after each item, with a named step "Item k of n"; finished items are kept in the memo, so each question's replay does not redo them. The page shows the partial output read-only (also while waiting for a question); the server still refuses edits of an unfinished run. BOQ to Tender publishes its steps with the running child's run id (`ctx.ensure_child`), so the package page shows the matching run's items as they appear.
- **Not live yet:** T5 prices all items in one pass (its own to-do list shows the steps); T1 reads the file in one pass.
- **Tests:** per-item questions and replays, item 1 visible while item 2 is asked, `all remaining` answer, style rows in the prompt, examples only of the same style, the package visible while T2 runs, frontend running step. Backend 293, frontend 84.

### Fixes unlock Push; sent items are marked (Nov 17, 2026, M-68)

- The breakdown checks (no item code, no quantity) also run on the screen (`breakdownProblems`), so a warning goes when its cause is fixed. `breakdown` no longer counts as content that needs the server's recheck before approving; a changed title, unit or description still does. **Push, Push approved and Add all save first** (`afterSave` / `pushAfterSave`) and then open the confirmation, whose preview is the server's own check (it still blocks an item the ERP would refuse).
- **Sent field:** an item whose push proposal is `executed` shows "Sent to ERP as template: <name>" (`SentField`), turns green and is locked (no approve, title or breakdown edit, no second Push); the review header counts "Sent to ERP: k of n proposed templates". The state is read from the run's proposals, so it survives a reload. Frontend 86 tests.

### Consistency reviewer (Nov 17, 2026, M-69)

- **Built:** `consistency.py` (`clusters`, `apply_fixes`, `ConsistencyReviewer`), run by T2 as plan step 5 after the per-item loop (live progress per group through `publish_partial`). Output: `TitleLine.breakdown_before`, `TitleLine.consistency`. T2 prompt `t2-5`.
- **Screen:** the item card lists the changes with their reasons ("Made consistent with items 1: N changes") and has **Undo** (restores `breakdown_before`, client side, saved with the next Save or Push); a sent item shows none; the review header counts the adjusted items.
- **Tests:** `test_consistency.py` (8: grouping rules and caps, fix verification, bounds, duplicates, change cap, through T2 with the original kept and the change listed, consistent group unchanged, no review without similar items, replay does not ask again, audit counts only, no ERP write); frontend note and Undo tests. Backend 301, frontend 88.
- **Not run live;** the quality of the model's fixes on real BOQs is not measured.

### Inventory, librarian, precedents, price lists (Nov 17, 2026, M-70)

- **Data (migration 0005):** `inventory_documents`, `inventory_chunks` (`vector(1536)`, hnsw cosine index), `inventory_prices` (same). `models.Vector` is a small pgvector column type (no extra package): sent as text and cast. The test database creates the `vector` extension in `conftest`. Production Postgres uses the `pgvector/pgvector:pg16` image.
- **Indexing is a run:** the hidden agent `tender.indexer` (`AgentDefinition.hidden`) reads, chunks and embeds (`ctx.embed` -> `llm.client.embed` through the same `GatewayTransport`; embedding vectors are summarised in `llm_calls`). Upload, reindex and approved pushes create its run for the user; the admin must switch the indexer on with a connection and a model (otherwise 409 "Inventory is not switched on").
- **API:** `POST/GET /departments/{slug}/inventory`, `GET/PATCH/DELETE /inventory/{id}`, `POST /inventory/{id}/reindex`; members read and upload, the uploader or an admin changes or deletes; another department's documents answer 404.
- **Librarian:** queries (model) -> embeddings -> vector search -> judge by number (model) -> pack from the original text; used by T2 per item ("Company references", `TitleLine.references` shown as "Based on") and by T5 for price list rows (`librarian.price_rows`; source "Price list", flags "price list" and "price list is older than the limit", fx question also for old lists; the user still sees only the final rate).
- **Precedents:** after a confirmed push, `inventory.record_precedents` stores each executed template with a breakdown as an `approved_breakdown` document (source `run`), once, and queues its indexing with the pusher's token; never when the Inventory is off or the ERP refused.
- **Tab:** `components/inventory-panel.tsx` (upload with type, list by type with status, rows read, skipped rows, turn off, delete; approved precedents under "From approved runs").
- **Tests:** `test_inventory.py` (chunking, price columns, indexing through the gateway, Arabic list, scan marked not indexed, vector search rules, permissions, upload errors, hidden agent), `test_librarian.py` (7), `test_precedents.py` (4), `test_price_lists.py` (3), frontend inventory and references tests. Backend 324, frontend 92.
- **Not run live:** the embedding model through the real connection (zero-retention routing for embeddings is not verified), real price lists and the quality of retrieval.

### Sprint 2 closeout (Nov 18, 2026, M-72)

- **S21 pass:** an embedding call and a web-search call went through OpenRouter with zero retention forced; embedding size 1536 as the migration expects.
- **Earlier-Tender rates:** the pricing reader can read `Tender` with the child rows `Tender Labor Item`, `Tender Equipment Item`, `Tender Subcontract Item` (item, rate, currency) on the dev ERP; `pricing_agent._tender_rates` uses them for labour, equipment and subcontract items (source "Tender rate", date = the Tender's last change, no unit conversion since the rows state none). Not tested against real purchase-sized data; dev rows are test data.
- **Internet price search:** see C34. Not measured: how often the pages carry a usable price for Egyptian items, and cost per search (about one small model call plus the provider's search).
- **Live progress:** T5 and scanned T1 pages; spreadsheets finish in one pass, so there is nothing to show.
- **Scans in the Inventory:** uses the indexer's own model; a text-only model gives the plain reason "choose a model that can read images". Scan accuracy for Arabic documents is unmeasured.
- **Health:** the check appears only while T5 is on.
- **Tests:** backend 331, frontend 94.

### Built after closeout: engineer-style breakdown prompt (M-73, Nov 18, 2026)

- **Prompt `t2-7`:** `SUGGEST_RULES` rewritten as a senior Egyptian tender engineer's method (understand the item, derive the resources from the method, quantify with unit and basis, check itself); the earlier loose rules, typos and duplicated language rule are gone; the M-37/M-40/M-66/M-70 rules are kept. The marker `## Breakdown rules` stays.
- **Schema:** `LineSuggestion.analysis` (trade, main element, specification, unit, scope, method steps) comes before `lines`; `SuggestedLine` gained `unit` and `basis`. Copied into `BreakdownLine.unit` / `.basis` and shown in the breakdown editor ("Basis (unit): …").
- **Inputs:** `suggest_prompt` now sends the BOQ unit (`SourceLine.uom`, or "not given: infer it"). **Temperature 0** for the suggestion call through a new `temperature` argument of `AgentContext.run_json`. Memoised answers from `t2-6` runs still load (unit and basis empty).
- **Not built (step 2, needs a plan):** norms table per trade, trade classifier, code validator with one retry, breakdown scoring on the golden set.
- **Tests:** backend 332, frontend 94.

### Built after closeout: unit and basis for the judge and the reviewer (M-74, Nov 18, 2026)

- **Prompt `t2-8`:** `JUDGE_RULES` uses the unit a suggestion was given in as a hint between near-identical candidates (same kind of measure, or one a store converts routinely), never as the only reason to reject; `judge_prompt` prints "Suggested unit" when known (`item_rag.Want.unit`, filled from T2's suggestion).
- **Consistency reviewer:** `consistency_prompt` prints each line as `item x qty unit (basis: …)`; `CONSISTENCY_RULES` compares quantities in the same unit, leaves differences the basis explains, and asks for a `basis` with a changed quantity; `Fix.basis` (optional) is written onto the line by `apply_fixes` for an accepted `set_qty` or `replace_with`.
- **Unchanged:** `QUERY_RULES`; the code checks on fixes (bounds, real lines, at most 6 changes) and on judged items (a real candidate of the right Item Group).
- **Tests:** backend 334, frontend 94.

### Built: learning events, Part A (Nov 28, 2026, M-77, M-85)
- **Migration 0006** and models `LearningEvent`, `LearnedMapping`, `ModelCache` (the last two are created for Parts B and C and unused).
- **`services/learning.py`** and hooks as in C35. Write-only: no agent or screen reads the events yet.
- **Tests:** backend 342 passed (8 new in `test_learning.py`). Migration 0006 upgraded and downgraded on a scratch database. Frontend untouched.
- **Not built (later parts):** grouping, parallel items, tools, cache, verifier (Part B); reuse before the model, mining, rules, token and cost report (Part C).
