# BRD & PRD: Friends Co-worker

Nov 18, 2026 · Tarek Mohamed · Version 1.28 (draft for approval)

> **Changes in 1.28 (M-85, M-86, 2026-11-28):** new FR-LRN-10 (retention of learning events, M-86).  Tarek approved the plan for §8.18 and §8.19 (defaults: reuse only for names equal after normalising, parallel limit 5, the $0.50 per-turn cap stays, cost report on the item card and the usage page, style questions up front). **Part A is built: FR-LRN-01 (recording) is done** as write-only `learning_events` (migration 0006 also creates `learned_mappings` and `model_cache` for the next parts). Nothing reads the events yet.
>
> **Changes in 1.27 (M-83, 2026-11-28):** Tarek **sticks to DeepSeek** for the breakdown agent: matching by meaning also uses a DeepSeek model (the cheap `deepseek-v4-flash-0731` first), not Nemotron; Claude Haiku 5.5 was suggested as a challenger for Arabic and English construction wording and is **not adopted** (FR-BKD-01).
>
> **Changes in 1.26 (M-81, M-82, 2026-11-28):** Tarek answered Q26..Q29. **Q29:** no free model; matching by meaning uses a **cheap paid model with zero retention** (M-51 stands), starting with `nvidia/nemotron-3.5-lightning`, compared on the golden set with `deepseek-v4-flash-0731` and `nemotron-3-nano-30b-a3b` (FR-BKD-01). **Q26:** QTO tolerance is a run setting that can also be set per trade (FR-QTO-04). **Q27:** the per-stage verifiers, the ±15% rate benchmark, RateObservations and the per-line audit record are **confirmed** (§8.20). **Q28:** the QTO drawing order is **confirmed** (FR-QTO-05).
>
> **Changes in 1.25 (M-75..M-80, 2026-11-28):** scope for the next work after Sprint 2, docs only (no code changed). (1) **Approval gates stay as built** (breakdown Push, pricing view); pricing writes nothing until the ERP method exists; no formal stage-5 package or Tender write for now (§8.17). (2) **No auto-pass:** every item goes to the engineer; confidence only orders the review and shows warnings (FR-GAT-02). (3) **Mining and continuous learning that also saves tokens** (new §8.18, FR-LRN-01..09): engineer edits, approvals, rejections and chosen ERP items are recorded; confirmed mappings and style answers are reused before the model is called; caching; only the closest rules and examples are sent; a token and cost report per item; learned rules are versioned, engineer-approved and reversible; no model retraining. (4) **Breakdown agent optimisation, approved by Tarek** (new §8.19, FR-BKD-01..10): free OpenRouter model for meaning-matching only, the strong model (DeepSeek, as today) for generation; items run in parallel with small context; near-duplicate lines are grouped; about four model tools; a verifier only after generation. (5) **Per-stage verifiers and a +/-15% rate benchmark** with a per-line audit record (new §8.20, FR-VER-01..04) are **proposals** (Q27). (6) **QTO stage between Intake and Breakdown** (new §8.21, FR-QTO-01..07): tolerance is a **per-run setting, default 0%**; **built after the learning work**; DWG/DXF and vector PDF first, scans last (order proposed, Q28); per trade or global still open (Q26). New open questions Q26..Q28.
>
> **Changes in 1.24 (M-74):** the unit and basis that T2 now gives each line are used downstream (prompt `t2-8`): the **item retrieval judge** (FR-AGT-14) sees the unit a suggestion was given in as a hint between near-identical ERP items, and the **consistency reviewer** (FR-AGT-16) sees each line's unit and basis, compares quantities in the same unit, leaves differences the basis explains and writes the new basis when it changes a quantity.
>
> **Changes in 1.23 (M-73):** T2 breaks a BOQ item down **the way a senior Egyptian tender engineer does** (new **FR-AGT-17**, prompt `t2-7`): it first writes its reading of the item (trade, main element, specification, unit, scope, method of execution), then derives the resources from the method, and gives every suggested line its **own unit and the basis of its quantity** (norm, arithmetic, waste), which the engineer sees under the line. The BOQ unit is now given to the model, and the breakdown call runs at temperature 0 so the same item gets the same answer. Norm tables per trade, a code validator of quantities and breakdown scoring on the golden set are the next step (open, not in this version).
>
> **Changes in 1.22 (M-72):** Sprint 2 closeout. **FR-PRC-02 (internet price search) and FR-PRC-06 (its audit) are built** and no longer on the cut line: the engineer starts it for one item; only the item name and unit are sent; results are web references to choose from. New **FR-PRC-10:** labour, equipment and subcontract items are priced from the rates on earlier Tenders' resource rows (final rate only, same age limit). The Inventory now reads **scanned PDFs** (FR-INV-02 widened). T5 and scanned pages in T1 show **live progress** (FR-AGT-16 note). The admin Health page checks the **pricing reader account** (FR-MON). Sprint 2's remaining items are the live golden-set run, the real reader account and the browser check.
>
> **Changes in 1.21 (M-71):** consolidation, no new scope. The release plan (§14), the Tender agent roadmap (§13.1: T4 is not an agent, T6 and the chat are built, the internal agents), the Sprint 2 user stories (§12.4, US-31..37), the KPIs (§15), the traceability matrix (§18) and the glossary (§19) now match what is built through M-70. Rule from Tarek: every change updates the technical design and the other docs (M-71).
>
> **Changes in 1.20 (M-70):** a department **Inventory** tab for the engineer's own reference documents (each with a type), an internal **librarian agent** that finds the relevant passages through embeddings-based RAG when an agent runs, **precedents** from engineer-approved pushes, and **price lists** as a source for the pricing agent (FR-INV-01..06). Inventory and precedents are reference context, not memory or lessons (rules 9 and 10 stand).
>
> **Changes in 1.19 (M-69):** an **internal consistency reviewer** checks T2's output: similar BOQ items must have near-similar breakdowns; it fixes differences itself, lists every change on the item and lets the engineer undo (FR-AGT-16).
>
> **Changes in 1.18 (M-67):** the breakdown style is chosen **per BOQ item**, it **leans** the breakdown (the agent follows the balance of existing ERP templates of that style; subcontract does not force one subcontract item), and T2 works **one item after another with live progress** (FR-AGT-15 rewritten).
>
> **Changes in 1.17 (M-66):** the engineer chooses the **breakdown style (self implementation or subcontract)** after the parser and the titles and before T2 suggests a breakdown, in T2 and in BOQ to Tender; the style controls what is suggested (FR-AGT-15).
>
> **Changes in 1.16 (M-65):** the Tender chat may **look up Tenders** (read only, as the signed-in user, no amounts); it still has no ERP write tool (FR-ORC-02 reads: orchestrators have no ERP *write* tools of their own).
>
> **Changes in 1.15 (M-64):** the **Tender chat is built** (FR-ORC-01): one chat turn is one run of the department's orchestrator agent, which can list the agents the user may run, **start one right away** (a normal run of that user, with its own cost, audit and approvals), list recent runs and report how a run is going; it has no ERP tools, never states a number itself and never tells prices (M-57). It stays disabled with no model call when nothing is runnable, and needs the administrator to switch it on with a model.
>
> **Changes in 1.14 (M-63):** when T2 suggests breakdown items from model knowledge, an **item retrieval step** compares each suggestion with the real ERP Items (the model writes search words, the code searches the ERP as the user, the model judges the candidates, the code checks the choice is a real candidate) and shows the best real item as a **suggestion the engineer accepts** (FR-AGT-14). New FR-AGT-14; M-38 stands (no item is taken or created without the engineer).
>
> **Changes in 1.13:** the usage page shows cost **per agent, per model and per task** (one run), with the **time spent** on every run, and clicking an agent or a model filters the other tables (FR-USE-06). Why: Tarek asked to see where the money and the time go, not only totals by one grouping at a time.

> **Changes in 1.12:** **every agent shows a to-do list** on its page (FR-AGT-10 widened from "an agent that works through a list"). Code-driven agents (all four Tender agents) declare their steps and the platform writes and advances the list itself; a model-loop agent must call `update_plan` first, and the platform fills a list from the run's steps if it did not. Why: no Tender agent showed a to-do list, because only model-loop agents were given the `update_plan` tool.

> **Changes in 1.11 (M-55, M-57, M-58):** (1) **Subcontract prices:** the unit price of an Approved Subcontractor Contract line is the price for the subcontract part of a Tender line (FR-PRC-07). (2) **Tender users never see actual purchase or contract prices:** T5 shows only the final rate with its basis, document count and flags (FR-PRC-08). (3) **Exception to principle 3:** the pricing agent's price reads (Purchase Invoice, Purchase Order, Supplier Quotation, Subcontractor Contract, exchange rates) use one dedicated **platform service account**, read only, not the signed-in user's session (FR-PRC-09). All writes and every other agent stay as the user.

> **Changes in 1.10 (M-43):** guardrails for FR-PRC-02..05 confirmed. **Changes in 1.10:** the pricing agent (T5) gets two optional price sources for a line with no recent price: an engineer-triggered internet price search and engineer-uploaded price lists kept on the platform (new section 8.16, FR-PRC-01..06; M-42). Both are Could priority in Sprint 2 and sit on the cut line (doc 05 §14). Also recorded in doc 05: pricing rules M-41.
>
> **Changes in 1.9:** Sprint 2 planning. Q16 answered: all six Tender agents stay in Sprint 2 (risk recorded in doc 04; cut line in doc 05). Q11 answered: agent memory (MEM) becomes its own short sprint after Sprint 2, and Contracting moves one sprint later. Q20 answered: Tarek supplies golden-set BOQs during the sprint. New questions Q24 (reuse contracting-hub code) and Q25 (acceptable cost per BOQ line). Problem definition [04](04-problem-definition-sprint-2.md), technical design [05](05-technical-design-sprint-2.md) and agent specs in [agents/](agents/) added.
>
> **Changes in 1.8:** the department orchestrator chat (FR-ORC-01) moves from Sprint 1 to Sprint 2. The only Sprint 1 agent needs an uploaded file, so an orchestrator would have nothing to call, and the run engine must first be split so a tool can start a child run. FR-ORC-02 and FR-ORC-03 stay in Sprint 1 (the disabled orchestrator agent rows are seeded and configurable). The department Chat tab shows a placeholder until Sprint 2.
>
> **Changes in 1.7:** the agent page now shows run progress and the agent's own to-do list (FR-AGT-09, FR-AGT-10, Sprint 1), and in Sprint 2 lets the agent ask the user a question with options and lets the user chat with the agent to say what is wrong, after which the agent revises its output as a new version (FR-AGT-11..13, US-29, US-30, UX principle 6). Open questions Q22, Q23. Decisions M-14, M-15.
>
> **Changes in 1.6:** the zero-retention/no-training trade-off moved out of the risks table, to be discussed with model selection (Q21).
>
> **Changes in 1.5:** Tender agent candidates defined: BOQ parser, breakdown engineer, item summariser, template pusher, pricing agent and Tender orchestrator, plus suggested extras (§13.1); ODS accepted (FR-AGT-05); Q16–Q20.
>
> **Changes in 1.4:** every lesson taught to an agent now needs the admin's approval before it is used, after a test that it does not break the agent (rule 10, BR-15, FR-USR-08, FR-MEM-05..08, 12, 13, routes, US-23, 24, 28, KPIs, risks, Q12).
>
> **Changes in 1.3:** reworked reporting into a **report and dashboard builder**: the agent writes a Python data script and a UI layout with the user, step by step; on Save both are stored and run later with no AI (§8.14 rewritten as BLD, rule 8, BR-14, OBJ-7, FR-USR-09, US-15..20, routes, roadmap, KPIs, risks, Q6–Q10, Q14–Q15).
>
> **Changes in 1.2:** added agent memory and learning: personal preferences per user, lessons taught by staff that grow each agent's skill book (OBJ-8, BR-15, rule 9, §8.15 MEM, FR-USR-08, US-21..27, KPIs, risks, Q11–Q13).
>
> **Changes in 1.1:** added AI-generated custom reporting for Management (OBJ-7, BR-14, rule 8, §8.14 RPT, US-15..20, roadmap, KPIs, risks, Q6–Q10).

> Related: [01 Problem Definition, Sprint 1](01-problem-definition-sprint-1.md) · [03 Technical Design, Sprint 1](03-technical-design-sprint-1.md)

---

## Part A: Business requirements (BRD)

### 1. Purpose and vision

Friends Co-worker is Friends Construction and Development's internal AI workplace. Every department has a tab with its own AI agents, and each department's orchestrator coordinates them. The agents read company documents (PDFs, scans, images, Excel), prepare ERPNext entries and answer questions from ERPNext data. A human approves every change before it reaches the ERP.

The aim is to make data entry faster and better controlled for technical staff, and to raise productivity, without exposing company data to AI providers that keep it or learn from it.

### 2. Business objectives

| ID | Objective | Measure |
| --- | --- | --- |
| OBJ-1 | Faster data entry into ERPNext from documents | Minutes per document, manual vs. agent (target −50% for agent-supported documents) |
| OBJ-2 | Consistent, regulated data: entries follow company rules regardless of who types them | Share of proposals approved without correction (target ≥ 80% per mature agent) |
| OBJ-3 | Higher productivity across departments | Weekly active users; documents processed per user per week |
| OBJ-4 | Confidential data stays protected | Model calls without a zero-retention guarantee = 0 |
| OBJ-5 | AI cost is visible and controlled | 100% of calls costed; no budget overrun |
| OBJ-6 | One platform for all department agents | New agents need no platform change |
| OBJ-7 | Management builds its own reports and dashboards and runs them any time without a developer or an AI | A new report or dashboard built and saved in ≤ 30 min; saved ones run in ≤ 10 s with zero AI cost |
| OBJ-8 | Agents get better with use: what staff teach them once, they apply from then on | Repeat corrections (same correction after a lesson exists) ≤ 5%; first-time-right rises month over month per agent |

### 3. Stakeholders and personas

| Persona | Department/role | Goals | Pain today | Technical comfort |
| --- | --- | --- | --- | --- |
| Department engineer/accountant ("Operator") | Tender, Contracting, Finance, Procurement, … | Enter documents into the ERP quickly and correctly; teach the agent once instead of correcting it every time | Retyping BOQs, contracts and invoices; errors found late | Low to medium |
| Department head | Each department | Team output, quality, cost of AI use; control what agents learn | No view of who did what, or how well | Low |
| System admin | IT / ERP owner (Tarek) | Control access, models, keys, budgets and ERP connection; approve what agents learn; audit | Each AI tool configured separately | High |
| Management | Executive | Productivity gains and spend under control; their own custom reports and dashboards on company performance, built once, improved over time, run any time | No consolidated AI usage view; a new or changed report needs a developer or manual Excel work (to confirm, Q6) | Low |

### 4. Business requirements

| ID | Requirement | Rationale | Priority |
| --- | --- | --- | --- |
| BR-01 | Staff use their existing ERPNext account to sign in; no second password. | Adoption; one identity; ERP permissions remain the authority | Must |
| BR-02 | No AI agent, including orchestrators, may change ERP data without approval from the human who ran it. Agents create drafts only and never submit, cancel or delete. | Accountability; ERP integrity | Must |
| BR-03 | All company data is confidential. It may only be sent to AI providers that guarantee zero data retention and no training. | Confidentiality of costs, prices, contracts, finance, personnel | Must |
| BR-04 | Each department has its own tab, agents and orchestrator; users see only the departments they are granted. | Separation of duties; simplicity | Must |
| BR-05 | Only the system admin manages users, access, models, keys, budgets and system settings. | Governance | Must |
| BR-06 | Each agent can use a different AI model and provider, chosen by task complexity and sensitivity. | Cost and quality balance | Must |
| BR-07 | AI usage (tokens, cost in USD, also shown in EGP) is visible per agent, department, user and model, with monthly budgets. | Cost control | Must |
| BR-08 | Every AI response is kept for review for a configurable period so hallucinations can be detected and reported. | Trust; continuous improvement | Must |
| BR-09 | The app works in Arabic and English and is usable by non-technical staff. | Workforce language; adoption | Must |
| BR-10 | The app can be installed on any server and pointed at any ERPNext instance from settings. The dev VM is for development and testing only. | Portability; separate production | Must |
| BR-11 | Agents accept PDF (text and scanned), images and Excel sheets. | Real document formats in use | Must |
| BR-12 | The platform is secure, monitored and maintainable by a small team. | Two-person team; long life | Must |
| BR-13 | Departments are delivered incrementally: platform first, then Tender, then Contracting, then other departments. | Value early; manageable risk | Must |
| BR-14 | Management can build its own reports and dashboards by telling an agent what they need, step by step. The agent writes the data script and the screen; on Save both are kept, so the user can run them any time without the agent. Every figure is computed from ERP data, never invented by the AI. | Decisions on current data; no developer per report; no AI cost or wait for routine reports; reports improve over time instead of being rebuilt | Must |
| BR-15 | Agents learn and remember. Each user's preferences are kept and applied only to that user's runs. Lessons that staff teach an agent are kept, tested, approved by the admin and applied to every future run of that agent, so its skills grow incrementally without a code change. | Consistency (OBJ-2); less repeated correction; company know-how stays in the company | Must |

### 5. Business rules and policies

1. **Human-in-the-loop.** Reading ERP data within the user's own permissions needs no approval. Every create or update is a *proposed action* that the user who ran the agent approves or rejects. Proposals expire after 7 days (configurable).
2. **Drafts only.** Agents may create or update documents only while they are drafts (docstatus 0). Submit, cancel, amend, delete and rename are never available to agents.
3. **Act as the user.** Every ERP call uses the signed-in user's own ERP session, so an agent can never exceed the user's ERP permissions. **One exception (M-58):** the pricing agent's read-only price lookups use a dedicated service account, because Tender users must not see purchase or contract prices (FR-PRC-08, FR-PRC-09).
4. **Zero-retention providers only.** A model connection is usable only if zero retention and no training are enforced per request (OpenRouter) or attested by the admin under a provider contract (other endpoints).
5. **Approval right is a grant.** A user may run an agent without the right to approve its writes. Write steps are then hidden, and they use the agent's results as advice only.
6. **Budgets are hard limits.** At 80% of a monthly budget the admin sees an alert; at 100% the agent or department stops until the next month or until the admin raises the limit.
7. **Retention.** AI prompts, responses and uploaded files are kept 7 days by default (admin-configurable). Who-did-what metadata, costs and approvals are kept 365 days (admin-configurable).
8. **Reports and dashboards.** They only read the ERP, so they need no approval.
   - **AI builds, code runs.** The agent is used only while building or changing a report. It writes a Python script that fetches and calculates the data, and a screen layout that shows it. A saved report or dashboard runs that script and layout with no AI call.
   - **Read-only, as the viewer.** Scripts run in an isolated sandbox. They have no network, files or ERP access of their own; their only data source is a read-only ERP client acting as the person running the report. Sharing a report shares the script and layout, never the data: each viewer sees what their own ERP permissions allow.
   - **Kept as business records.** Saved scripts, layouts and issued report editions are not AI payload, so the 7-day purge does not apply to them (their retention is Q9).
9. **Learning.** Agents have two kinds of memory:
   - **Personal preferences** belong to one user and apply only to that user's runs (e.g. "show amounts in thousands", "answer me in Arabic", "group my BOQ by trade"). Two users of the same agent can have opposite preferences.
   - **Lessons** are company know-how taught to an agent (e.g. "client X numbers BOQ items as 3.2.1a; keep the letter"). They apply to every user's runs of that agent and together form its **skill book**.
   - Precedence: platform rules (drafts only, approval, zero retention) > the agent's definition > lessons > personal preferences. A preference may change how results are shown and which defaults are used; it may never override a lesson or a company rule.
   - Nothing enters memory silently. A preference is saved only when its user says so or confirms a suggestion; a lesson becomes active only after the admin approves it (rule 10). Uploaded documents and ERP data can never write to memory.
   - Memory is not AI payload: it is kept until removed. A disabled user's preferences stop applying; lessons they taught stay, credited to them.
10. **Admin approves every lesson.** A lesson changes how an agent behaves for everyone, so no lesson is used until the system admin approves it.
    - Before approving, the admin sees the lesson, its example, any conflicts with existing lessons, an automatic check that it does not try to change platform rules, tools or output format, and a test of the agent with the lesson (golden set, or a replay of a recent run).
    - The admin approves, rejects with a reason (sent to the teacher), or sends it back for changes. The same applies when a lesson is edited or re-enabled.
    - A department may add its own check first (Review lessons grant); that check is optional and never replaces the admin's approval.
    - Making an agent forget is always allowed without approval: the admin or a department reviewer can disable a lesson at once, and the admin can roll the skill book back.
    - An admin may approve a lesson they taught themselves; the audit records it.

### 6. Constraints, assumptions, dependencies

- **Team:** two people: Tarek (product owner, admin, tester) and Claude (architect and builder). Sprints last at most 1 week.
- **AI provider:** OpenRouter, with the same API key as contracting-hub.
- **ERPNext:** Frappe v14 (site1.local in dev). The production ERP version is to be confirmed. The `contracting` app's external API (`api/external/v1.py`) is available for Tender and Contracting agents.
- **Dev VM:** no sudo or Docker, 3.3 GB free RAM. Production goes on a separate host via Docker Compose.
- **Assumption:** the production ERP keeps the standard Frappe login API.

---

## Part B: Product requirements (PRD)

### 7. Product overview

```mermaid
flowchart TB
  subgraph Shell["Friends Co-worker"]
    H["Home<br/>my departments, my pending approvals, recent runs"]
    subgraph Depts["Department tabs (one per department)"]
      DT["Tender"]:::s2
      DC["Contracting"]:::s3
      DO["Finance · Treasury · Procurement · Stores · Projects · Planning & Cost Control · HR · QA/QC · Document Control · Management"]:::later
    end
    AP["Approvals inbox"]
    RH["My runs & AI responses"]
    ADM["Admin: users & access · departments · agents · model connections · usage & budgets · audit · settings · health"]
  end
  H --> Depts
  Depts --> AP
  Depts --> RH
  classDef s2 fill:#e6f0ff,stroke:#0d2b4e
  classDef s3 fill:#f5efe3,stroke:#b3812f
  classDef later fill:#f2f2f2,stroke:#999
```

Inside a department tab:
- **Agent cards** run a repeatable task through a short form plus files.
- **Skill book** per agent: the lessons it has learned, who taught and approved them, and lessons waiting for approval.
- **Reports and dashboards** (enabled first for Management): the department's saved reports and dashboards, built with the builder agent and run without it.
- The **orchestrator chat** takes a request in natural language and routes it to the right agent(s).
- Department **run history** and **pending approvals**.

Every run ends with a result the user can read, the evidence behind each value, and zero or more **proposed ERP actions** to approve.

### 8. Functional requirements

Priority: Must / Should / Could. Release: S1, S2, S3 or Later.

#### 8.1 Authentication (AUTH)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-AUTH-01 | Sign in with ERPNext username/email and password; the password is passed to the ERP once and never stored. | Must | S1 | BR-01 |
| FR-AUTH-02 | The ERP session is kept server-side (encrypted); the browser holds only an http-only app session cookie. | Must | S1 | BR-01, BR-12 |
| FR-AUTH-03 | App session ends on logout, at idle timeout (default 8 h) or when the ERP session expires; the user is asked to sign in again. | Must | S1 | BR-12 |
| FR-AUTH-04 | Login rate-limited per IP and per username. | Must | S1 | BR-12 |
| FR-AUTH-05 | An ERP user with no grants sees a "no access yet — contact the admin" page. | Must | S1 | BR-04 |
| FR-AUTH-06 | Single sign-on (Google Workspace / Microsoft 365). | Could | Later | BR-01 |

#### 8.2 App shell and design (SHELL)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-SHELL-01 | Friends branding: logo (imported from the ERP), navy #0D2B4E and gold #B3812F palette, Arabic-capable font. | Must | S1 | BR-09 |
| FR-SHELL-02 | Arabic (RTL) and English (LTR), switchable per user, remembered; default follows the user's ERP language. | Must | S1 | BR-09 |
| FR-SHELL-03 | Side navigation lists only granted departments; Admin section only for admins. | Must | S1 | BR-04, BR-05 |
| FR-SHELL-04 | Home page: granted department tiles, pending approvals count, recent runs. | Must | S1 | BR-13 |
| FR-SHELL-05 | Responsive down to phone width; touch-friendly approvals. | Should | S1 | BR-09 |
| FR-SHELL-06 | Plain-language errors with the next step ("Your ERP session expired — sign in again"). | Must | S1 | BR-09 |

#### 8.3 Departments (DEPT)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-DEPT-01 | One page per department, created from data (name in Arabic and English, icon, order, active). Seeded with 12 departments: Tender, Contracting, Finance, Treasury, Procurement, Stores, Projects (Site Execution), Planning & Cost Control, HR, QA/QC, Document Control & ISO, Management. | Must | S1 | BR-04 |
| FR-DEPT-02 | A department with no agents shows an empty state ("Agents for this department are coming"). | Must | S1 | BR-13 |
| FR-DEPT-03 | Department page: agent cards, orchestrator chat, department runs, pending approvals. | Must | S1 | BR-04 |
| FR-DEPT-04 | Admin can add, rename, reorder and deactivate departments; optionally link to an ERP Department. | Must | S1 | BR-05 |

#### 8.4 User and access management (USR) — admin only
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-USR-01 | List users who have signed in, and pre-register any ERP user by email (validated against the ERP). | Must | S1 | BR-05 |
| FR-USR-02 | Grant/revoke department membership (view). A user may have several departments. | Must | S1 | BR-04 |
| FR-USR-03 | Grant per agent: **Run** and **Approve writes**. | Must | S1 | BR-02, BR-05 |
| FR-USR-04 | Enable/disable a user in the app (independent of ERP); disabling ends their sessions. | Must | S1 | BR-05 |
| FR-USR-05 | Mark users as app admin. The first admin is created from the command line at install. | Must | S1 | BR-05 |
| FR-USR-06 | Per-user monthly budget (optional). | Should | S1 | BR-07 |
| FR-USR-07 | Every access change is written to the audit log (who, when, before/after). | Must | S1 | BR-12 |
| FR-USR-08 | Grant per agent: **Teach** (submit lessons) and **Review lessons** (optional department check before admin approval; can disable a lesson). Approving lessons is reserved to admins. | Must | S2 | BR-15, BR-05 |
| FR-USR-09 | Grant per department: **Build** (create and edit reports and dashboards with the builder agent). Department members without it can run reports shared with them. | Must | Later | BR-14 |

#### 8.5 Agent framework (AGT)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-AGT-01 | Agents are defined in code (task, input schema, output schema, tools, prompt version, required model capabilities) and registered to one department. | Must | S1 | BR-06, BR-12 |
| FR-AGT-02 | Agent read tools call the ERP as the user; write tools only create proposed actions. | Must | S1 | BR-02 |
| FR-AGT-03 | Agent outputs are validated against their schema; each extracted value carries evidence (file, page/cell, quote) and confidence. | Must | S1 (framework) | BR-08 |
| FR-AGT-04 | Runs execute in the background with live progress; the user can cancel. | Must | S1 | BR-09 |
| FR-AGT-05 | Inputs: PDF text, scanned PDF, images (JPG, PNG, WEBP, TIFF), Excel and spreadsheets (XLSX, XLS, ODS, CSV); limits on size and pages, set by the admin. | Must | S1 | BR-11 |
| FR-AGT-06 | Spreadsheet numbers and PDF text layers are read by code; models are used for scans, structure and matching. | Must | S1 | OBJ-2 |
| FR-AGT-07 | A platform test agent proves the end-to-end path (file → model → ERP read → proposal → approval → ERP draft). | Must | S1 | BR-13 |
| FR-AGT-08 | Edit a proposed action's fields before approving. | Must | S2 | OBJ-2 |
| FR-AGT-09 | The agent page shows run progress as named steps (file read, model call, tool call, evidence check, done), live and again after a page reload. | Must | S1 | BR-09 |
| FR-AGT-10 | **Every agent** shows a to-do list on the agent page from the moment it starts: items with a state (to do, doing, done, skipped), updated live and kept for audit. An agent whose steps are fixed in code declares them and the platform advances them; an agent that plans for itself writes its own list with `update_plan`. A list is never left with an open item when a run finishes. | Must | S1 (widened in 1.12) | BR-09 |
| FR-AGT-11 | An agent may ask the user a question with options (and optional free text). The run pauses as "waiting for you" until the user answers, then resumes; an unanswered question expires (Q22). | Must | S2 | BR-09 |
| FR-AGT-12 | Chat with the agent on the agent page. The user can say what is wrong; the agent revises and produces a new numbered version of its output. Earlier versions stay readable, and proposals of the replaced version are withdrawn (status superseded). | Must | S2 | BR-09 |
| FR-INV-01 | Each department has an **Inventory** tab. Members upload documents (Excel, ODS, CSV, PDF with a text layer), each with a **type** (price list, previous project's breakdown, rate analysis, specification, supplier quotation, other), a title and notes; the list shows status, passages and price rows read, and rows that could not be read. Only the uploader or an admin deletes or turns off a document; other departments see nothing. | Must | S2 | BR-01 |
| FR-INV-02 | Documents are read and **embedded by an internal indexer agent** through the model gateway (zero retention, caps, usage) into a pgvector index; price lists also get their price rows read (item, unit, rate; rows that fail are counted, never guessed). A scanned PDF is read page by page by the indexer's vision model (a model without vision gives a plain "not indexed" reason). | Must | S2 | BR-02 |
| FR-INV-03 | When an agent runs, an internal **librarian agent** selects the relevant documents through RAG: model-written Arabic and English queries, vector search over the department's enabled documents of the wanted types, a model judging by number, and a pack built from the original text with its sources named. An empty Inventory costs nothing. The agent shows which documents its result was based on (titles only). | Must | S2 | BR-01 |
| FR-INV-04 | **Learning from previous runs:** a template the engineer approved and pushed is stored in the Inventory as an `approved_breakdown` precedent (its BOQ item, title, style and final breakdown), visible in the tab and removable, and found by later runs. Nothing is stored from unapproved output. | Must | S2 | BR-15 |
| FR-INV-05 | The pricing agent uses **price list rows** as a source: a list counts even when older than the age limit, flagged "price list is older than the limit" (M-43); the user sees only the final rate, the document count and flags (M-57). | Must | S2 | BR-01 |
| FR-INV-06 | The Inventory is reference context, **not memory**: it never changes an agent's rules, cannot override a lesson or a company rule, and documents never write to memory (rule 9). | Must | S2 | BR-15 |
| FR-AGT-17 | **Engineer-style breakdown (T2, M-73).** For an item with no template, the model first states its reading of the item (trade, main element, every specification number, BOQ unit, scope such as labour only or supply only, and the method of execution in steps), then derives materials, labour, equipment and subcontract from the method, following Egyptian practice and the company's templates and references. Every suggested line carries the resource's own unit and a one-line basis of its quantity (norm, arithmetic, waste; "assumed:" when the BOQ text does not fix it), shown to the engineer under the line. The model is given the BOQ unit, and the call runs at temperature 0 for repeatable answers. Never a price. | Must | S2 | BR-13 |
| FR-AGT-16 | **Consistency of similar items (T2, M-69).** After T2 has built the proposals, an internal reviewer groups similar proposed items (same style and unit, similar text), asks a model what differs without a reason in the BOQ texts, and applies verified fixes (add a line a sibling has, align an item or a quantity). Each change is listed on the item with its reason, the original breakdown is kept, and the engineer can **Undo**. It never changes style and writes nothing to the ERP. The reviewer sees each line's unit and basis, compares quantities in the same unit, leaves differences the basis explains, and a changed quantity gets its new basis (M-74). | Must | S2 | BR-01 |
| FR-AGT-15 | **Breakdown style per item (T2, M-66, M-67).** For each BOQ item with no template the engineer chooses **self implementation** or **subcontract** ("all remaining" answers, or a style given on the form, save clicks), after the titles and before the breakdown. The style **leans** the suggestion: T2 reads the closest existing ERP templates built the same way and follows their balance of parts (a close one lends its breakdown); it does not force or strip parts. T2 works **item by item with live progress**: each item's step and finished proposal appear on the page as they are done, also inside BOQ to Tender. | Must | S2 | BR-01 |
| FR-AGT-14 | **Item retrieval for suggested breakdown items (T2, M-63).** A suggested resource that no code or identical name settles is searched in the ERP item list with several model-written search words (Arabic, English, synonyms), the hits are ranked by code, and a model judges which real item is the same resource; the code verifies that the choice is one of the real hits and fits the part. The result is shown pre-selected with a reason and **the engineer accepts it**; the agent never takes or creates the item. Item names only go to the model, never prices. The judge also sees the unit the suggestion was given in, as a hint between near-identical items, never as the only reason to reject (M-74). | Must | S2 | BR-01 |
| FR-AGT-13 | Each correction made in the chat is stored as feedback on the run for the quality metrics. It may feed agent memory (§8.15) only through the admin approval of rule 10. | Should | S2 | BR-08 |

#### 8.6 Orchestrators (ORC)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-ORC-01 | Each department has an orchestrator chat that routes a request to that department's agents the user may run, and summarises results. **Built in Sprint 2 (M-64):** starts the agent right away, reports on runs from whitelisted fields only, no ERP tools. | Should | S2 | BR-04 |
| FR-ORC-02 | Orchestrators have no ERP write tools of their own; writes come only from agents, as proposals. | Must | S1 | BR-02 |
| FR-ORC-03 | Orchestrator model and settings are configurable like any agent. | Must | S1 | BR-06 |
| FR-ORC-04 | A cross-department orchestrator (e.g. Tender won → Contracting). | Could | Later | BR-13 |

#### 8.7 Approvals (APR)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-APR-01 | Approvals inbox: the user's pending proposals with a readable preview (fields, table rows) and a diff for updates. | Must | S1 | BR-02 |
| FR-APR-02 | Only the user who ran the agent, holding the Approve grant, can approve; admin can reject/expire but not approve others' proposals. | Must | S1 | BR-02 |
| FR-APR-03 | At approval the executor re-checks the grant, expiry, draft status and that the target was not changed since the proposal; then calls the ERP as the user. | Must | S1 | BR-02 |
| FR-APR-04 | Each proposal executes at most once (double-click safe). The created/updated ERP document is linked from the run. | Must | S1 | BR-02 |
| FR-APR-05 | Reject with optional reason; the reason is fed back into the agent's quality metrics. | Should | S1 | BR-08 |
| FR-APR-06 | Approve several proposals of one run together. | Should | S2 | OBJ-1 |

#### 8.8 Model connections and agent settings (MDL) — admin only
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-MDL-01 | Model connections: name, kind (OpenRouter / OpenAI-compatible), base URL, API key (encrypted, never shown again, last 4 characters visible), active. | Must | S1 | BR-06 |
| FR-MDL-02 | OpenRouter connections always send zero-retention and no-training provider preferences; models without a zero-retention endpoint are not selectable. | Must | S1 | BR-03 |
| FR-MDL-03 | Other connections require the admin to attest "provider guarantees zero retention and no training" before use. | Must | S1 | BR-03 |
| FR-MDL-04 | Model catalogue per connection (refreshable): price per million tokens in/out, context length, vision, tools, structured output. | Must | S1 | BR-06, BR-07 |
| FR-MDL-05 | Per-agent settings page: enabled, connection, model (filtered by the agent's required capabilities), temperature, max output tokens, timeout, monthly budget, per-run cost cap; usage charts for that agent. | Must | S1 | BR-06, BR-07 |
| FR-MDL-06 | "Test connection" button with latency and a sample cost. | Should | S1 | BR-12 |
| FR-MDL-07 | Fallback model per agent when the primary is unavailable. | Could | S2 | BR-12 |

#### 8.9 Usage, cost and budgets (USE)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-USE-01 | Record per model call: input/output/cached tokens, cost USD, latency, model, provider, status. | Must | S1 | BR-07 |
| FR-USE-02 | Dashboard: cost and tokens by day/month and by department, agent, user, model; USD with EGP at the admin-set rate. | Must | S1 | BR-07 |
| FR-USE-03 | Monthly budgets per agent and department (and optional per user): alert at 80%, block at 100%; budget events audited. | Must | S1 | BR-07 |
| FR-USE-04 | Per-run cost cap aborts a runaway run. | Must | S1 | BR-07 |
| FR-USE-05 | Export usage to Excel. | Should | S2 | BR-07 |
| FR-USE-06 | The usage page shows cost, tokens and calls per agent, per model and per task (one run, with its agent, user, models and **time spent**); clicking an agent or a model filters the other tables; a task row opens its run. Totals equal the sum of the recorded calls. | Must | S2 | BR-07 |

#### 8.10 Audit and hallucination review (AUD)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-AUD-01 | Run detail: inputs (file viewer), structured output with evidence, every AI call's full prompt and response, tool calls, proposals and decisions. | Must | S1 | BR-08 |
| FR-AUD-02 | Users and admin flag a run or AI call as Correct / Partly correct / Incorrect / Hallucination, with a note. | Must | S1 | BR-08 |
| FR-AUD-03 | Admin audit page: all runs with filters (department, agent, user, model, flag, status, date) and admin/config events. | Must | S1 | BR-08, BR-12 |
| FR-AUD-04 | Quality metrics per agent and model: flag rate, approval-without-edit rate, rejection rate. | Must | S1 | BR-08 |
| FR-AUD-05 | Payload retention (default 7 days) and metadata retention (default 365 days) purge automatically. | Must | S1 | BR-08, BR-03 |
| FR-AUD-06 | Golden-set evaluation runner per agent (re-run saved samples after a prompt or model change). | Should | S2 | BR-08 |

#### 8.11 System settings (SET) — admin only
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-SET-01 | ERP connection: base URL, site host header, TLS verification, "Test connection". Changing it signs everyone out. | Must | S1 | BR-10 |
| FR-SET-02 | Retention periods, proposal expiry, upload limits, allowed file types, USD→EGP rate. | Must | S1 | BR-07, BR-08 |
| FR-SET-03 | Branding: import the logo from the ERP or upload one. | Should | S1 | BR-09 |

#### 8.12 Health and monitoring (MON)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-MON-01 | Health page: app, database, Redis, workers, ERP reachability, model provider reachability, queue length, disk and memory. | Must | S1 | BR-12 |
| FR-MON-02 | Structured application logs that never contain prompts, keys or sessions. | Must | S1 | BR-03, BR-12 |
| FR-MON-03 | Optional export of traces to self-hosted Langfuse and errors to a Sentry-compatible server (GlitchTip), switched on by configuration. | Should | S1 (hooks), production (servers) | BR-12 |

#### 8.13 Deployment (DEP)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-DEP-01 | Dev mode on the dev VM without sudo/Docker (launcher script, embedded PostgreSQL, app's own Redis). | Must | S1 | BR-10 |
| FR-DEP-02 | Production package: Docker images + Compose (app, worker, PostgreSQL, Redis, web server, optional observability profile), `.env.example`, install and upgrade guide, database migrations on start. | Must | S1 | BR-10 |
| FR-DEP-03 | Nightly database backup with retention, and a restore procedure. | Must | S1 | BR-12 |

#### 8.14 Report and dashboard builder (BLD)

A platform capability, enabled first for Management. A **builder agent** works with the user in a split screen: chat on one side, a live preview on real ERP data on the other.

```mermaid
flowchart LR
  subgraph Build["Build mode (agent, AI cost)"]
    A["User: what I need to achieve<br/>'see cash and margin per project each month'"] --> B["Agent writes / changes<br/>Python data script + screen layout"]
    B --> C["Script runs in sandbox<br/>live preview on real ERP data"]
    C -->|"'add retention per project'<br/>'make this a bar chart'"| B
  end
  C -->|"Save"| D[("Saved report / dashboard v N<br/>script + layout + parameters")]
  subgraph Run["Run mode (no agent, no AI cost)"]
    D --> E["User picks period / filters"]
    E --> F["Sandbox runs saved script<br/>as the user, read-only"]
    F --> G["App renders saved layout"]
  end
  G -->|"Edit"| B
```

**What gets saved**

| Part | Content |
| --- | --- |
| Data script | Python with one entry point, `run(params, erp) -> datasets`. `erp` is a read-only client (list, count, get document, run a standard ERPNext report) bound to the person running it. Returns named datasets with declared columns and types. |
| Parameters | The inputs the user picks at run time: period, company, project, department, etc., with defaults (e.g. "last month"). |
| Layout | The screen, described in a structured layout format and drawn by the app from its own components: filters, KPI tiles, tables (sorting, grouping, totals), charts (bar, line, area, pie, stacked), text and sections or tabs, each bound to a dataset. Friends branding, Arabic/English, RTL and phone layout come from the app. |
| Definitions | Each metric's business meaning in plain words (e.g. "Revenue = submitted Sales Invoices, net of returns, posting date in period"). |
| Version note | What changed and who saved it. |

| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-BLD-01 | Builder page: the user describes what they want to achieve; the agent asks what it needs to know, then writes the data script and the layout and shows a live preview on real ERP data. | Must | Later | BR-14 |
| FR-BLD-02 | Incremental building: each request ("add a column", "split by quarter", "make this a chart", "show only active projects") changes the script and/or layout and refreshes the preview. Each step can be undone. | Must | Later | BR-14 |
| FR-BLD-03 | Save: stores the script, layout, parameters and definitions as a new version of a named report or dashboard. Earlier versions can be viewed and restored. | Must | Later | BR-14 |
| FR-BLD-04 | Run mode: opening a saved report runs its script in the sandbox and draws its layout, with no AI call and no model cost. The user changes parameters and reruns. | Must | Later | BR-14, BR-07 |
| FR-BLD-05 | Edit: "Edit with agent" reopens the builder on the saved version; the user continues building and saves a new version. | Must | Later | BR-14 |
| FR-BLD-06 | Dashboards: built the same way, with several widgets on one page, each fed by a dataset of the dashboard's script. They refresh when opened and on a chosen interval while open (default 15 min; minimum set by the admin). A user can pin a dashboard to Home or to a department tab. | Must | Later | BR-14 |
| FR-BLD-07 | Script sandbox: separate process with no network, no file system and no imports outside an allowlist (standard library for dates, decimals, statistics and collections; data libraries as approved by the admin). It has CPU, memory and time limits, and it talks to the ERP only through the platform's read-only ERP gateway (rule 8). | Must | Later | BR-02, BR-03, BR-12 |
| FR-BLD-08 | Every script is checked before preview and before save: a static check for forbidden calls and imports, a test run, and a check that the output matches the declared datasets. Failures go back to the agent to fix, with a plain message to the user. | Must | Later | BR-12 |
| FR-BLD-09 | The ERP client records each query a script makes (DocType or report, filters, rows returned). Clicking any figure shows its source and lists the ERP records behind it. | Must | Later | BR-14, BR-08 |
| FR-BLD-10 | The builder shows each metric's definition in plain words; the user confirms definitions before the first save. Where a standard ERPNext report exists (e.g. Profit and Loss, Accounts Receivable), the agent uses it as the source, and the builder shows a reconciliation against it. | Must | Later | BR-14, BR-08 |
| FR-BLD-11 | Library per department: reports and dashboards with owner, version, last run and sharing; search and filter. | Must | Later | BR-14 |
| FR-BLD-12 | Share with named users who belong to the department; they can run it and, with the Build grant, copy it to build their own version. Only the owner (or users the owner names as editors) can save new versions. | Should | Later | BR-04, BR-14 |
| FR-BLD-13 | Editions: the user can save a run's result as a dated edition, so a past period can be reopened exactly as issued. | Should | Later | BR-14 |
| FR-BLD-14 | Export a report or dashboard view to PDF and Excel in Arabic or English, with Friends branding. | Should | Later | BR-09, BR-14 |
| FR-BLD-15 | Optional "Explain this" in run mode: an AI commentary on the figures shown, where every statement cites a figure on screen. It is labelled as AI-written, costs a model call, and is off unless the user clicks it. | Could | Later | BR-14, BR-08 |
| FR-BLD-16 | Scheduled runs that email or notify a report's result. Depends on Q8 (how to read the ERP when the user is not signed in). | Could | Later | BR-14 |
| FR-BLD-17 | Limits set by the admin: rows per query, queries per run, run time, refresh interval. Build sessions are ordinary agent runs (cost, budgets, audit); saved runs are logged (who, which version, parameters, duration) without AI cost. | Must | Later | BR-07, BR-12 |
| FR-BLD-18 | The admin can view any saved script and layout, disable a report, and see which reports query which DocTypes. | Must | Later | BR-05, BR-12 |
| FR-BLD-19 | The builder applies the user's personal preferences (units, language, chart style, standard sections) to new reports (MEM-01); lessons taught to the builder agent (e.g. "revenue excludes inter-company invoices") apply to everyone's new reports (MEM-04). | Should | Later | BR-14, BR-15 |

#### 8.15 Agent memory and learning (MEM)

Applies to every agent and orchestrator, so new department agents learn the same way without platform changes.

```mermaid
flowchart LR
  subgraph P["Personal (one user)"]
    U1["User says 'remember…'<br/>or confirms a suggestion"] --> PM["My preferences<br/>per agent"]
  end
  subgraph L["Shared (all users of the agent)"]
    T["Engineer teaches a lesson<br/>plain words + example from a run"] --> CHK["Automatic checks<br/>conflicts · rule-change attempts · test run"]
    CHK --> DR["Department check<br/>(optional)"]
    DR --> R{"Admin approval"}
    CHK -.->|"no department check"| R
    R -->|"approve"| SB["Skill book, version N+1"]
    R -->|"reject / send back"| X["Back to the teacher, with reason"]
    FB["Rejections, edits, flags"] -.->|"suggested lesson"| T
  end
  PM --> RUN["Next run<br/>loads relevant lessons + this user's preferences"]
  SB --> RUN
  RUN -->|"run records what it used"| AUD["Run detail / audit"]
```

| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-MEM-01 | Personal preferences per user, per agent (or for all agents of a department). Saved when the user says "remember…" in chat or uses "Remember this" on a run or proposal. Applied only to that user's runs. | Must | S2 | BR-15 |
| FR-MEM-02 | "My memory" page: the user sees, edits, pauses and deletes their preferences. The admin can view them; other users cannot. | Must | S2 | BR-15, BR-05 |
| FR-MEM-03 | When a user makes the same change to an agent's output or proposals repeatedly (default 3 times), the agent suggests saving it as a preference; it is saved only if the user confirms. | Should | S2 | BR-15 |
| FR-MEM-04 | Teach a lesson: a user with the Teach grant writes a lesson in plain language for an agent, optionally attaching an example from a run (input, what the agent did, what was right). Tags link the lesson to ERP entities (client, supplier, project, item group) when relevant. | Must | S2 | BR-15 |
| FR-MEM-05 | Admin approval: a lesson becomes active only when an admin approves it (rule 10). If the agent has a department check, a user with the Review lessons grant checks it first. The approval screen shows the lesson, its example, conflicts with existing lessons, the automatic checks and the test results (MEM-06). Admins see a count of lessons waiting and are notified of new ones. | Must | S2 | BR-15, BR-05 |
| FR-MEM-06 | Test before approval: the agent is run with and without the lesson, on its golden set (AUD-06) when it has one, otherwise on a recent run chosen by the admin, and the results are shown side by side. Automatic checks flag lessons that try to change platform rules, tools, output format or approval steps; such lessons cannot be approved. A lesson that lowers golden-set accuracy needs an override reason. | Must | S2 | BR-15, BR-08, BR-12 |
| FR-MEM-07 | Skill book: an agent's active lessons are versioned. Every change (add, edit, disable, roll back) creates a new version and an audit event with before/after and who taught, checked and approved. Disabling needs no approval; edits and re-enabling go through admin approval again. | Must | S2 | BR-15, BR-12 |
| FR-MEM-08 | Each run records the skill-book version, the lessons and the preferences it used; the run detail lists them. A user can flag a lesson as wrong from the run; the admin is notified and decides whether to keep or disable it. | Must | S2 | BR-15, BR-08 |
| FR-MEM-09 | Precedence is enforced: platform rules > agent definition > lessons > personal preferences. When a preference conflicts with a lesson, the lesson applies and the user is told why. | Must | S2 | BR-15, OBJ-2 |
| FR-MEM-10 | Only memory relevant to the run is loaded (agent, tags, ERP entities in the inputs), within a token budget per agent set by the admin; memory sent to models goes through the zero-retention gateway like any prompt. | Must | S2 | BR-15, BR-03, BR-07 |
| FR-MEM-11 | Memory is written only by a human action (say, confirm, teach, approve). Agents cannot write memory from uploaded documents, ERP data or their own output. | Must | S2 | BR-15, BR-02 |
| FR-MEM-12 | Suggested lessons: rejection reasons, edits before approval and hallucination flags that repeat across users are grouped into suggested lessons; a user with the Teach grant can submit one, and it then needs admin approval like any lesson. Never activated automatically. | Could | Later | BR-15, BR-08 |
| FR-MEM-13 | Lessons not used for 180 days (configurable) are listed for the admin and department reviewers, who can retire them. | Could | Later | BR-15 |

#### 8.16 Price sources for the pricing agent (PRC)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-PRC-01 | The pricing agent (T5) uses ERP prices within the maximum age (default 2 months, M-41). A line with none gets a "no recent price" flag. | Must | S2 | BR-01 |
| FR-PRC-02 | For a line with no recent price the engineer may ask the agent to **search the internet** for prices. It is never automatic. Only the generic item name and unit leave the platform (no project, supplier, quantity or company data). Each result shows its web address, date and a note (a quote is not kept), is labelled "web price – check", and is never chosen as the price without the engineer. The admin turns the option off by switching the agent `tender.price_search` off. **Confirmed (M-43), built M-72.** | Could | S2 (built, M-72) | BR-03 |
| FR-PRC-03 | The engineer may **upload a price list** (Excel, CSV, text or scanned PDF) with its supplier, date and currency. The agent reads it, and each row is matched to an ERP Item; a row with no ERP Item must be given an item code by the engineer before it is used (as M-38). | Could | S2 (cut line) | BR-01 |
| FR-PRC-04 | Uploaded price lists are **kept on the platform** until the owner or an admin deletes them. They are not removed by the payload retention purge. **Visible to the Tender team** (users granted the Tender department); only the uploader or an admin can delete (M-43). | Could | S2 (cut line) | BR-03 |
| FR-PRC-05 | Price list rates count as a price source for T5. A list **counts even if older than the maximum age, but with a visible warning** that its date is older than the limit (M-43). | Could | S2 (cut line) | BR-01 |
| FR-PRC-06 | Every web search and every price list upload, view and deletion is recorded in the audit log. | Could | S2 (built, M-72; audit event `web_search`, counts only) | BR-12 |
| FR-PRC-07 | The unit price on a line of an **Approved Subcontractor Contract** for a work item template is the price for the subcontract part of a Tender line that uses that template (newest contract by default). The pricing age limit applies to a contract price too: an older contract is not a price. **M-55, M-59.** | Must | S2 | BR-01 |
| FR-PRC-08 | **Tender users never see actual purchase or contract prices.** T5's result shows per item only the final rate, its basis, the number of documents behind it and flags; no supplier, document name, date, individual price or "old" reference price, in the screen, the API, exports and logs. The engineer may switch the basis or type a rate. **M-57.** | Must | S2 | BR-03 |
| FR-PRC-09 | T5 reads purchase and contract prices with a dedicated, read-only **platform service account** held on the server, never the user's session; the use is audited (run, agent, item count, never the prices). Exception to principle 3. **M-58.** | Must | S2 | BR-03, BR-12 |
| FR-PRC-10 | **Labour, equipment and subcontract prices.** For these parts T5 reads the rate of the same Item on earlier Tenders' own resource rows (newest first, within the age limit, converted at the engineer-confirmed rate). The user sees only the final rate, basis, count and the flag "rate from an earlier Tender" (FR-PRC-08). Price lists (FR-PRC-05) and Approved contracts (FR-PRC-07) remain sources. **M-72.** | Must | S2 | BR-01 |

#### 8.17 Tender approval gates and review (GAT)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-GAT-01 | The Tender flow keeps the gates as built: the **breakdown** gate (per-line approval, then Push to the ERP as templates) and the **pricing view** gate. **Pricing writes nothing to the ERP** until the ERP method for Tender rates exists (doc `erp/01`). There is **no formal stage-5 package or Tender write** for now; Add all to Tender stays an engineer action on ticked lines (M-52). | Must | S2 (as built) | BR-02 |
| FR-GAT-02 | **No auto-pass.** Every item goes to the engineer for approval, however high its confidence. Confidence and flags only **order** the review (flagged and low-confidence first) and show warnings; "select all without flags" (M-52) ticks lines for the engineer, it never approves without them. | Must | Next | BR-02, BR-08 |

#### 8.18 Mining and continuous learning with token savings (LRN)
Extends agentic item retrieval (FR-AGT-14) and the self-implementation/subcontract style question (FR-AGT-15). It is **not** model training and not agent memory (§8.15): it is a store of engineer-confirmed facts the code consults before it calls a model.
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-LRN-01 | Record, per item and per run: the engineer's **edits as diffs** against the proposal, **approvals**, **rejections**, the **ERP item chosen** for each search, and the **style answer** (self or subcontract). | Must | S2+ (built, Part A, M-85) | BR-08, BR-07 |
| FR-LRN-02 | **Reuse before the model:** an engineer-confirmed item mapping or style answer for the same (or normalised-equal) text is offered first and the model is not called for that step. | Must | Next | BR-07 |
| FR-LRN-03 | **Cache** repeated model calls for identical input (same prompt version, model and normalised input); the cache key includes the prompt version so a changed prompt never serves old answers. | Must | Next | BR-07 |
| FR-LRN-04 | **Send only the closest rules and examples** to the model (ranked, capped by a token budget), not the whole rule book or all precedents. | Must | Next | BR-07 |
| FR-LRN-05 | A **token and cost report per item** (and per run) shows tokens in/out, cached tokens, calls avoided by reuse and cost, so savings are measured, not assumed. | Must | Next | BR-07 |
| FR-LRN-06 | **A reused suggestion still needs the engineer's approval** (FR-GAT-02); reuse changes who writes the suggestion, never who decides. | Must | Next | BR-02 |
| FR-LRN-07 | **Learned rules are versioned and engineer-approved** before they are used; every use records the rule version; an approved rule can be **rolled back** to an earlier version. Learning only from approved items. | Must | Next | BR-08, BR-15 |
| FR-LRN-08 | Mining runs over recorded edits and approvals to **propose** rules and synonym mappings (for example "plaster includes mesh", "this subcontract name = that ERP item"); proposals wait for approval and never apply themselves. | Should | Next | BR-15 |
| FR-LRN-09 | **No model retraining or fine-tuning.** Improvement comes only from stored rules, mappings, examples and caching. Learning respects zero retention (BR-03) and the confidentiality of prices (FR-PRC-08). | Must | Next | BR-03 |
| FR-LRN-10 | **Retention of learning events (M-86):** the setting `retention.learning_days` (default 365). The daily purge deletes learning events older than that which never became a learned mapping or rule. Events behind an approved mapping or rule are kept; the rule carries its own value, so it works even if the source event is deleted. | Must | Part C | BR-03, BR-15 |

#### 8.19 Breakdown agent optimisation (BKD)
Approved by Tarek on 2026-11-28 (M-78). Changes how T2 is run internally; the engineer-facing results and gates stay as in FR-AGT-14..17.
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-BKD-01 | **Two model roles.** A **cheap paid model with zero retention** (M-51 stands: no free models, Q29) is used only for matching by meaning (different names for the same material or subcontract); use a DeepSeek model (M-83): `deepseek-v4-flash-0731` first; Nemotron and Haiku are not used unless Tarek reopens it. **Generation uses the strong model**, the DeepSeek model the app already uses. Prices and quantities are never sent to the matching model. | Must | Next | BR-06, BR-07 |
| FR-BKD-02 | **Items run in parallel**, each with a small context, instead of one item after another with a long shared context; live progress (FR-AGT-15) stays per item. | Must | Next | BR-09, BR-07 |
| FR-BKD-03 | **Near-duplicate BOQ lines are grouped**; a group is broken down once and the quantities are fanned out to its lines. A **difference check** finds lines in a group that need slightly different materials and breaks them out. Replaces the after-the-fact grouping of FR-AGT-16 where grouping already happened. | Must | Next | BR-07, BR-13 |
| FR-BKD-04 | **Verifier only after generation.** A breakdown that comes from a matched template is already engineer-approved and is not verified again. | Must | Next | BR-07 |
| FR-BKD-05 | The model gets **about four tools** (candidates, final list set in the design: search item, search templates/examples, search rules, unit conversion). **Engineer and system actions (edit, approve, upsert template) are hidden from the model.** Each tool returns the **ranked top 3 with scores**. | Must | Next | BR-02 |
| FR-BKD-06 | **Code does all the math** (quantities, totals, unit conversions, waste); the model supplies norms and basis only. | Must | Next | BR-08 |
| FR-BKD-07 | **Per-item context** = the item, its specification lines, the 2-3 closest approved examples and a few trade rules, placed behind a **stable cached prefix**; output is **structured**. | Must | Next | BR-07 |
| FR-BKD-08 | **Repeated items are cached** (FR-LRN-03). | Must | Next | BR-07 |
| FR-BKD-09 | **Learn only from approved items** (FR-LRN-07). | Must | Next | BR-15 |
| FR-BKD-10 | **Golden-set measurement** before and after: match accuracy, edit distance to the approved breakdown, tokens and cost per item, time per BOQ. The change ships only if quality is not lower. | Must | Next | BR-08 |

#### 8.20 Per-stage verifiers and rate benchmark (VER) — confirmed by Tarek (Q27, M-82)
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-VER-01 | each stage has a **code verifier** first (schema, units, totals, items exist and fit their part); an **LLM specification reviewer** may follow later. | Should | Next | BR-08 |
| FR-VER-02 | a **+/-15% unit-rate benchmark** compares each priced line's rate with history and flags it outside the band. | Should | Next | BR-08 |
| FR-VER-03 | history comes from **normalised RateObservations**, built by **incremental ingestion** of Purchase and Tender history (only new documents each time). Observations are server-side only (FR-PRC-08). | Should | Next | BR-08 |
| FR-VER-04 | a **per-line audit record**: rate source and date, template version, match score, agent version. | Should | Next | BR-12 |

#### 8.21 Quantity take-off from drawings (QTO)
A new stage **between Intake and Breakdown** (M-79, M-80). Built **after** the learning work (§8.18).
| ID | Requirement | Priority | Release | BR |
| --- | --- | --- | --- | --- |
| FR-QTO-01 | Drawings (**DWG/DXF, vector PDF, scans**) are converted into **one common drawing model** (layers, entities, text, scale), so later steps do not depend on the file format. | Should | After learning | BR-11, BR-13 |
| FR-QTO-02 | **Measurements are made in code** from the drawing model (lengths, areas, counts); a model may only help to read legends and labels, never to produce a number. | Should | After learning | BR-08 |
| FR-QTO-03 | Measured quantities are **reconciled against the BOQ** line by line; a difference beyond the tolerance is flagged for the engineer. | Should | After learning | BR-08 |
| FR-QTO-04 | The **tolerance is a per-run setting, default 0%** (M-79), chosen by the engineer when the run starts. It can also be set per trade (Q26, M-82). | Should | After learning | BR-09 |
| FR-QTO-05 | **Drawing order (confirmed, Q28):** DWG/DXF and vector PDF first, scans last (Q28). | Should | After learning | BR-13 |
| FR-QTO-06 | The engineer approves every reconciled quantity (FR-GAT-02); nothing is written to the Tender from the QTO without approval. | Should | After learning | BR-02 |
| FR-QTO-07 | Each measurement keeps its evidence (file, layer or page, region) like other extracted values (FR-AGT-03). | Should | After learning | BR-08 |

### 9. Non-functional requirements

| ID | Category | Requirement | Target |
| --- | --- | --- | --- |
| NFR-01 | Security | OWASP ASVS level 1 controls; http-only, Secure, SameSite cookies; CSRF token on state-changing requests; strict Content Security Policy | Pen-test checklist passed before production |
| NFR-02 | Security | Secrets (API keys, ERP sessions) encrypted at rest with a key from the environment; never returned to the browser or logged | Automated test + log scan |
| NFR-03 | Privacy | 100% of model calls with zero-retention/no-training enforcement; agent SDK telemetry to third parties disabled | 0 violations |
| NFR-04 | Performance | Page load ≤ 2 s on LAN; API p95 ≤ 300 ms excluding model time; first run progress ≤ 2 s after submit | Measured on staging |
| NFR-05 | Scalability | 60 users, 10 concurrent runs on the minimum production host; scale by adding worker containers | Load test |
| NFR-06 | Availability | Business hours (Sun–Thu 8:00–18:00) ≥ 99%; automatic restart of failed containers | Health log |
| NFR-07 | Maintainability | Typed Python and TypeScript; ≥ 70% backend test coverage on platform code; migrations versioned; one README per layer | CI report |
| NFR-08 | Observability | Every run traceable from UI to each model and ERP call by run ID | Audit page |
| NFR-09 | Usability | A new operator completes a test-agent run and approval without training in ≤ 5 min | Demo observation |
| NFR-10 | Localisation | All UI strings in AR and EN; RTL layout verified on every page | Checklist |
| NFR-11 | Portability | Install on a clean Linux host with Docker in ≤ 1 hour following the guide; ERP target changeable without code change | First install |
| NFR-12 | Cost | Platform overhead (orchestrator routing) ≤ 10% of agent spend | Usage dashboard |

### 10. AI governance

- **What the AI may do alone:** read ERP data within the user's permissions, read uploaded files, call models through the gateway, write report and dashboard scripts and layouts that run only in the read-only sandbox, and write commentary on figures that code has computed.
- **What needs human approval:** every ERP create or update, as a draft, approved by the user who ran the agent; every lesson added to or changed in an agent's skill book, approved by the admin after a test run; every personal preference, confirmed by its user.
- **What the AI may never do:**
  - submit, cancel, amend, delete or rename ERP documents;
  - call arbitrary URLs;
  - read another user's runs;
  - change its own settings, skill book or a user's preferences without a human action;
  - write a number into a report that did not come from an ERP query;
  - run its own scripts outside the sandbox, or give a script network, file or write access.
- **Data flow to models:** only through the LLM gateway, only to zero-retention/no-training endpoints. Uploaded documents are treated as untrusted data, never as instructions.
- **Model selection policy:** each agent declares required capabilities (vision, tools, structured output, context). The admin picks the cheapest model that meets them and passes the agent's golden set. Sensitive or complex tasks may use stronger models.
- **Evaluation:** every agent has a golden set of real samples with correct outputs (see `ai-agent-spec`). An agent goes live when field accuracy ≥ 95% on unseen samples and no value lacks evidence.
- **Learning:** lessons change an agent's behaviour like a prompt change, so they are tested (golden set or replayed run), approved by the admin, versioned and reversible. Every run shows which lessons and preferences it used.
- **Monitoring:** flag rate, rejection rate and approval-without-edit rate per agent and model. An agent's flag rate above 5% in a week is reviewed.

### 11. UX principles and information architecture

1. **Designed for people who are not technical.** Short forms, drag-and-drop files, plain words, no AI jargon on operator screens.
2. **Show the source.** Every extracted value links to the page, cell or quote it came from. Low confidence is highlighted.
3. **Approve with confidence.** Proposals read like the ERP form they will create, with totals and a clear "Create draft in ERP" button.
4. **Arabic first-class.** Full RTL, Arabic numerals preference per user (later), mixed-direction text handled.
5. **One way to do things.** Task cards for repeatable work, chat for open questions; both create the same runs and proposals.
6. **See what the agent is doing, and steer it.** The agent page shows progress and the agent's to-do list while it works (S1). When the agent needs a decision it asks, with options, and waits; the user can tell it what is wrong in a chat and gets a new version of the result (S2).

| Route | Page | Who |
| --- | --- | --- |
| `/login` | Sign in | All |
| `/` | Home | Signed-in |
| `/d/:dept` | Department: agents, chat, runs, approvals | Members |
| `/d/:dept/a/:agent` | Agent page, opened from the agent's card: inputs, then progress and to-do list, review of outputs, questions from the agent and chat with it (S2), history | Run grant |
| `/d/:dept/reports` | Library of reports and dashboards | Department members |
| `/d/:dept/reports/:id` | Run a report or dashboard: parameters, results, sources, export, editions | Owner, shared users |
| `/d/:dept/reports/:id/build` | Builder: chat + live preview, versions, save | Owner and editors with the Build grant |
| `/d/:dept/a/:agent/skills` | Skill book: active lessons, versions, lessons waiting for approval, teach a lesson | Members (read), Teach, Review lessons, admin |
| `/runs/:id` | Run detail, evidence, AI responses, feedback | Owner, admin |
| `/approvals` | My pending proposals | Signed-in |
| `/admin/users` · `/admin/users/:id` | Users and grants | Admin |
| `/admin/departments` | Departments | Admin |
| `/admin/agents` · `/admin/agents/:id` | Agent settings and usage | Admin |
| `/admin/connections` | Model connections and catalogue | Admin |
| `/admin/lessons` | Lessons waiting for approval across all agents: checks, test results, approve / reject / send back | Admin |
| `/admin/usage` | Usage, cost, budgets | Admin |
| `/admin/audit` | Runs, AI responses, flags, admin events | Admin |
| `/admin/settings` | ERP connection, retention, limits, rate, branding | Admin |
| `/admin/health` | System health | Admin |
| `/profile` | Language, sessions | Signed-in |
| `/profile/memory` | My preferences per agent | Signed-in |

### 12. User stories and acceptance criteria (Sprint 1)

| ID | Story | Acceptance criteria | FR |
| --- | --- | --- | --- |
| US-01 | As an employee, I sign in with my ERPNext account. | Given valid ERP credentials, when I sign in, then I land on Home with my granted departments. Given wrong credentials, I see "Wrong username or password" and nothing is stored. After 5 failures in 10 min I am rate-limited. | AUTH-01..05 |
| US-02 | As an employee, I switch between Arabic and English. | When I switch to Arabic the whole layout is RTL, the setting persists across sessions. | SHELL-02 |
| US-03 | As an employee, I open my department tab. | Only granted departments appear in navigation; opening a non-granted department URL returns "No access". A department without agents shows the empty state. | DEPT-01..03 |
| US-04 | As the admin, I give a user access to a department and an agent. | When I grant Tender view + test agent Run/Approve, the user sees them on next page load; the change appears in the audit log with before/after. | USR-02, 03, 07 |
| US-05 | As the admin, I add an OpenRouter connection and choose a model for an agent. | The key is shown only as last 4 characters after save; only zero-retention models meeting the agent's capabilities are selectable; "Test connection" returns latency and cost. | MDL-01..06 |
| US-06 | As an employee, I run the test agent on a scanned PDF. | I see progress as named steps and the agent's to-do list while it works, then the summary with evidence (page numbers); a proposed ToDo appears in my approvals; the run shows tokens and cost. | AGT-01..07, AGT-09, AGT-10 |
| US-07 | As an employee, I approve the proposed ToDo. | The ToDo is created in the ERP under my user; the run links to it; clicking Approve twice creates one ToDo; a rejected proposal creates nothing. | APR-01..04 |
| US-08 | As a user without the Approve grant, I run the test agent. | I get the result; no proposal is created; the UI explains approval rights are needed to write to the ERP. | USR-03, APR-02 |
| US-09 | As the admin, I see what AI cost this month. | Usage page shows totals by department, agent, user, model in USD and EGP; numbers equal the sum of recorded calls. | USE-01, 02 |
| US-10 | As the admin, I set a $1 budget on the test agent. | At 80% an alert shows on the agent page and the dashboard; at 100% the next run is refused with a plain message and a budget event is audited. | USE-03, 04 |
| US-11 | As the admin, I review an AI response and flag a hallucination. | The audit page shows the full prompt and response; my flag is saved and counted in the agent's flag rate. After the retention period the payload is gone but the run's metadata and flag remain. | AUD-01..05 |
| US-12 | As the admin, I point the app to another ERP. | After saving a new ERP URL that passes "Test connection", all users are signed out and sign in against the new ERP. | SET-01 |
| US-13 | As the admin, I check system health. | Health page shows green/red for database, Redis, workers, ERP and model provider, plus memory and disk. | MON-01 |
| US-14 | As the system admin, I install the app on a new server. | Following the guide on a clean Docker host, the stack starts, migrations run, the first admin is created, and the health page is green within 1 hour. | DEP-02 |

#### 12.1 Report and dashboard builder (Later)

| ID | Story | Acceptance criteria | FR |
| --- | --- | --- | --- |
| US-15 | As a manager, I build a report by saying what I need. | When I ask to "see cash and margin per project each month", the agent asks what it needs, then shows a preview on real ERP data with each metric's definition. | BLD-01, 10 |
| US-16 | As a manager, I build my report step by step. | When I say "add subcontractor retention per project" and then "show margin as a bar chart", the preview updates after each step; I can undo the last step. | BLD-02 |
| US-17 | As a manager, I save my report and run it later without the agent. | After Save, opening the report and choosing October shows results with no AI call (zero model cost in the run log); figures equal the ERP's own reports for the same filters. | BLD-03, 04, 10 |
| US-18 | As a manager, I build a dashboard. | I build KPI tiles and charts the same way, save, and pin the dashboard to Home; it refreshes when opened without any AI call. | BLD-06 |
| US-19 | As a manager, I check where a number came from. | Clicking any figure shows its source and filters and lists the ERP records behind it. | BLD-09 |
| US-20 | As a manager, I share a report safely. | A department head I share it with can run it; figures respect their own ERP permissions, not mine; they cannot overwrite my version. A script that tries to open a URL or write to the ERP fails the safety check and is never saved. | BLD-07, 08, 12 |

#### 12.2 Agent memory and learning (S2)

| ID | Story | Acceptance criteria | FR |
| --- | --- | --- | --- |
| US-21 | As an operator, I tell the agent a preference once. | When I say "remember: show amounts without decimals", it is listed on My memory and my next run follows it. Another user's runs are unchanged. | MEM-01, 02 |
| US-22 | As two operators with opposite preferences, we both get our own way. | User A prefers grouping by trade, user B by floor; each one's runs of the same agent follow their own preference. | MEM-01 |
| US-23 | As an engineer, I teach the agent a lesson. | When I submit "client X's BOQ numbering keeps letter suffixes (3.2.1a)" with an example run, the lesson shows as waiting for admin approval; it is not used by any run until approved. | MEM-04, 05 |
| US-24 | As the admin, I approve a lesson. | I see the lesson, its example, conflicts, the automatic checks and the agent's results with and without the lesson; on approval the skill book moves to a new version and every user's next run of that agent applies it. If I reject it, the teacher sees my reason. | MEM-05..07 |
| US-25 | As a user, I see why the agent did something. | The run detail lists the lessons and my preferences that were used; I can flag a lesson as wrong, which returns it for review. | MEM-08 |
| US-26 | As a user, my preference cannot break a company rule. | If my preference conflicts with an active lesson, the lesson applies and the result says so in plain words. | MEM-09 |
| US-27 | As the admin, I undo a bad lesson. | Rolling the skill book back one version stops the lesson at the next run; the audit shows who taught, who approved and who rolled back. | MEM-07 |
| US-28 | As the admin, I block a lesson that would break the agent. | A lesson such as "skip the approval step" or "return the result as plain text" is flagged by the automatic checks and cannot be approved; the teacher is told why. | MEM-06 |

#### 12.3 Agent page: questions and chat (S2)

| ID | Story | Acceptance criteria | FR |
| --- | --- | --- | --- |
| US-29 | As an operator, I answer a question the agent asks. | When the agent needs a decision (for example which of two matching templates to use), the page shows the question with options and a "something else" field, the run shows "waiting for you", and after I answer the run continues; the question and my answer are kept on the run. | AGT-11 |
| US-30 | As an operator, I tell the agent what is wrong and get a new version. | In the chat I write "row 1.03 should be 40 ton, see page 3"; the agent replies, shows Version 2 of its result with the change marked, withdraws the proposal of Version 1, and Version 1 stays readable; my message is stored as feedback on the run. | AGT-12, AGT-13 |

#### 12.4 Tender agents (S2)

| ID | Story | Acceptance criteria | FR |
| --- | --- | --- | --- |
| US-31 | As a tender engineer, I run BOQ to Tender on a client BOQ. | One upload gives one package: a card per BOQ line with the BOQ text, the template (matched or proposed) and the breakdown by part with rates, basis and flags; a step I may not run is left out and named; a failed step stops the rest and keeps the earlier ones. | ORC-01, AGT-16 |
| US-32 | As a tender engineer, I choose how each item is built. | After the titles, each item without a template asks self implementation or subcontract (or the same for all remaining); the breakdown leans that way, following existing ERP templates, and items appear one after another while the run works. | AGT-15, AGT-10 |
| US-33 | As a tender engineer, I see real ERP Items suggested for what the model proposed. | A suggested item shows its reason; nothing is taken until I click Accept; Push stays blocked for an item with no code. | AGT-14 |
| US-34 | As a tender engineer, I see similar items get similar breakdowns. | Each change the reviewer made is listed with its reason and I can Undo it; a sent item shows none. | AGT-16 |
| US-35 | As a tender engineer, I fix a warning and push without a separate save. | The warning disappears when I fix it; Push, Push approved and Add all save first and then confirm; a sent item shows "Sent to ERP as template: name" and locks. | AGT-08, APR-06 |
| US-36 | As a department member, I keep my own reference documents in the Inventory. | I upload a typed document, see its status and delete it; agents use the relevant passages and show "Based on: titles"; an approved push appears under "From approved runs" and I can turn it off. | INV-01..06 |
| US-37 | As a tender engineer, I ask the chat to start work or report on a run. | The chat starts the agent right away and says what it started; it can list recent runs and find Tenders without amounts; it never shows prices or suppliers and has no ERP write. | ORC-01 |
| US-38 | As a tender engineer, I see why the agent chose each quantity. | Each line the model suggested shows its unit and basis (for example "350 kg/m3 / 50 kg = 7 bags", or "assumed: …"); a labour-only item has no materials; the same item run twice gives the same breakdown. | AGT-17 |

### 13. Agent roadmap

The capabilities below are **candidates**, drawn from the contracting-hub work and the existing contracting app. Each one is confirmed in its sprint's problem definition and agent spec, using real sample files.

| Release | Department | Candidate agents | Inputs → outputs | ERP touchpoints |
| --- | --- | --- | --- | --- |
| S2 | Tender | **Built (not yet run live):** **BOQ parser**, **BOQ breakdown engineer**, **BOQ item summariser**, **BOQ pricing agent**, the **BOQ to Tender** pipeline (T6) and the **Tender chat**; the **template pusher is not an agent** but the Push and Add-all actions (M-33); internal agents (item retrieval, consistency reviewer, librarian, indexer) and the **Inventory tab** (§13.1). **Tender Q&A**: questions about a Tender's lines and totals. | BOQ (Excel, ODS, PDF) → BOQ lines mapped to templates, broken down and priced → proposed Tender BOQ lines and templates | Tender, Tender BOQ Item, Work Item Template V2, Item, Purchase Order, Purchase Invoice, contracting v1 API |
| S3 | Contracting | **Subcontract intake**: read a scanned subcontract, match the supplier (by name or company; tax/CR/national ID if present), the project and the work items, then propose a Subcontractor Contract draft. **Contractor invoice intake**: progress quantities from a scan to a Contractor Invoice draft. | Contract/invoice scans → proposed contract/invoice drafts | Subcontractor Contract, Contractor Invoice, Supplier, Project, contracting v1 API |
| Later | Finance | Supplier invoice intake → Purchase Invoice draft | PDF/scan → PI draft | Purchase Invoice |
| Later | Treasury | Cheque photo intake → cheque records; cash-position Q&A | Images → drafts | cheques_management, Payment Entry (draft) |
| Later | Procurement | Supplier quotation comparison → Supplier Quotation drafts | PDFs/Excel → comparison + drafts | Supplier Quotation, RFQ |
| Later | Stores | Delivery note photo → Purchase Receipt draft | Image → draft | Purchase Receipt |
| Later | Projects / Planning | Daily site report summarisation; progress Q&A | Text/images → report | Project, Task, Timesheet |
| Later | Document Control & ISO | Procedure and work-instruction drafting | Text → document | Files only |
| Later | Management | **Report and dashboard builder**: the agent writes a Python data script and a screen layout with the user step by step; saved reports and dashboards run without AI (§8.14). | Plain-language need → saved script + layout → reports and dashboards run on demand | Read only: standard ERPNext reports (Profit and Loss, Accounts Receivable/Payable, General Ledger), Project, Sales/Purchase Invoice, Payment Entry, Tender, Subcontractor Contract, Contractor Invoice |
| Later | HR, QA/QC | To be defined with each department | — | — |

#### 13.1 Tender agents (candidates)

**As built (Nov 17, 2026):** T1, T2, T3, T5 and the pipeline T6 (`BOQ to Tender`, which shows one card per BOQ line) exist; **T4 is not an agent** (Push and Add all to Tender are confirmed actions, no model); the chat (`tender.orchestrator`) starts agents from plain words and reads status and a no-amount Tender lookup. T2 asks the breakdown style per item (FR-AGT-15), retrieves real ERP Items for its suggestions (FR-AGT-14), is checked by an internal consistency reviewer (FR-AGT-16) and uses the Inventory through the librarian (FR-INV-03). T5 reads price lists and Approved contracts (FR-PRC-07). The table and diagram below keep the original candidate view.

How they fit together: the orchestrator takes a BOQ document and runs the other agents in order. The engineer then reviews one screen and approves.

```mermaid
flowchart LR
  F["BOQ file<br/>Excel · ODS · PDF"] --> T1["T1 BOQ parser<br/>items, descriptions, qty, units"]
  T1 --> M{"Matching Work Item<br/>Template in ERP?"}
  M -->|"yes"| T2["T2 Breakdown engineer<br/>reuse template breakdown"]
  M -->|"no"| T3["T3 Item summariser<br/>proposed template title"]
  T3 --> T2b["T2 Breakdown engineer<br/>new breakdown from similar templates"]
  T2 --> T5["T5 Pricing agent<br/>rates from POs / PIs + suppliers"]
  T2b --> T5
  T5 --> REV["Engineer review<br/>one screen, edit, approve"]
  REV --> T4["T4 Template pusher<br/>new templates + resource items"]
  REV --> TL["Tender BOQ lines<br/>(proposals)"]
  T6["T6 Tender orchestrator"] -.->|"runs the chain"| T1
```

| # | Agent | Job | Input → output | ERP reads | ERP writes (proposals only) |
| --- | --- | --- | --- | --- | --- |
| T1 | **BOQ parser** | Reads the client BOQ and extracts every item with its number (keeping the client's numbering, e.g. 3.2.1a), sections and groups, description, unit (mapped to an ERP UOM) and quantity. A client BOQ arrives with no rates (M-22); price columns, if any, are ignored. Spreadsheet numbers are read by code; the model is used for structure and scanned pages. | BOQ file (XLSX, XLS, ODS, CSV, PDF, scan) → structured BOQ lines with evidence (sheet/cell or page) | UOM, Tender | Tender BOQ lines (`add_boq_lines`) when run alone |
| T2 | **BOQ breakdown engineer** | For each BOQ line, finds the matching Work Item Template V2 and reuses its breakdown. When there is none, builds one in the ERP's four parts (materials, labour, subcontract, equipment) with the quantity per unit and the total quantity for the line. **ERP templates are the source of truth**: similar existing templates come first, and the model's technical knowledge only fills gaps. Every breakdown line is labelled with its source ("template X", "similar templates", "model knowledge – check"). | BOQ lines → template match or proposed breakdown per line | Work Item Template V2 (and its four tables), Item (Labor, Subcontractors Items, Equipment and material groups), Tender BOQ Items of past Tenders | none of its own; feeds T4 and the orchestrator |
| T3 | **BOQ item summariser** | For a line with no template, proposes the template title (short, following ERP naming), plus its unit, category and description. Warns about near-duplicate existing names. | Unmatched BOQ line → proposed template title, unit, category, description | Work Item Template V2 names and categories | none of its own; feeds T4 |
| T4 | **Template pusher** | After the engineer approves, creates the missing templates in the ERP: name only (`create_work_item_template_draft`) or with the full priced breakdown (`create_work_item_template`). Creates missing labour, subcontract and equipment items (`create_resource_item`). Material items belong to the stock department and are only flagged, never created. | Approved titles + breakdowns → new templates and resource items | Work Item Template V2, Item | Work Item Template V2, Item (resource groups only) |
| T5 | **BOQ pricing agent** | Prices each breakdown line (material, labour, subcontract, equipment) from ERP history: Purchase Invoices and Purchase Orders for the same item, or for similar items when there is none. Shows the chosen rate with its **supplier**, date and source document, the alternatives (last, lowest, average), the price age and currency. It flags lines with no history or only old prices. Rates are taken from ERP documents by code; the model only suggests "similar item" matches, and those are labelled. | Breakdown lines → rate per line, supplier, evidence | Purchase Invoice, Purchase Order (Supplier Quotation if Q19 agrees), Item, Supplier, Currency Exchange | Rates on the Tender's own resource rows (not on templates, M-29); needs a new contracting API method (Q18) |
| T6 | **Tender orchestrator** | Takes a BOQ document and a Tender, runs T1 → T2/T3 → T5, and presents one review screen: each BOQ line with its template match, breakdown, prices, suppliers and flags. The engineer edits and approves per line or in bulk; approved items then go to T4 and the Tender. Details are agreed when the agents are specified. | BOQ file + Tender → one reviewable package | via the agents | via T4 and Tender line proposals |

Notes:
- **One review, many proposals.** The engineer approves the package once (FR-APR-06). Each ERP write is still its own proposal, executed only after that approval.
- **Templates are live master data.** Work Item Template V2 has no draft or submit state, so a template created by T4 can be used straight away by anyone. Q17 was answered with no marking (M-32): the review before approval is the control.
- **Learning.** Engineers' corrections to matches, breakdowns and prices become lessons (§8.15) after admin approval, for example "for client X, plaster includes the mesh".

**Other candidates to consider** (suggestions, to confirm with the Tender team):

| Agent | Job |
| --- | --- |
| Tender documents reader | Extracts the conditions from specifications and contract conditions (scope, payment terms, advance, retention, penalties, insurance, validity, deadlines) into a checklist with page references. |
| BOQ revision comparer | When the client reissues a BOQ or an addendum, compares it with the Tender's lines (added, removed, changed quantities) and proposes updates (`update_tender_boq_quantities`, `create_revised_version`). |
| Tender checker | Before a Tender is marked complete, flags lines without cost, unusual margins, stale prices, unit mismatches and missing templates. |
| Tender Q&A | Answers questions about a Tender's lines, costs and totals (already listed above). |

Suggested build order, with each step usable on its own: T1 → T3 + T4 → T2 → T5 → T6.

### 14. Release plan

| Release | Goal | Scope | Exit criteria |
| --- | --- | --- | --- |
| Sprint 1 (≤ 1 week) | Platform skeleton and governance | AUTH, SHELL, DEPT, USR, AGT-01..07, ORC-02..03, APR-01..05, MDL-01..06, USE-01..04, AUD-01..05, SET, MON, DEP, AGT-09, AGT-10 | Sprint 1 Definition of Done (doc 01) |
| Sprint 2 (≤ 1 week) | **Status: built through M-74, not yet run live (golden-set report, real pricing reader account and browser check pending).** Tender agents T1–T6 live in the Tender tab (all six, Q16; T4 became Push, M-33), plus AGT-14..17, INV-01..06, PRC-07 and the chat | Tender agents T1–T6 in the build order of §13.1, AGT-08, ORC-01 (with the run-engine split), AGT-11..13, APR-06, MDL-07, USE-05, AUD-06 | Golden-set accuracy ≥ 95%; data-entry time measured vs. manual |
| Next (after Sprint 2, sprint to be set; **Part A built**: LRN-01) | Gates, learning and a faster breakdown agent | GAT-01..02, LRN-01..10, BKD-01..10 | Golden set: breakdown quality not lower than today; tokens and cost per item measured and lower; every item still approved by an engineer |
| After learning | Quantity take-off | QTO-01..07 (VER-01..04 are in the Next row's scope when built) | Measured quantities reconcile to the BOQ within the per-run tolerance on sample drawings, DWG/DXF and vector PDF first |
| Sprint 3 (≤ 1 week) | Agents learn: preferences per user and lessons approved by the admin (Q11) | MEM-01..11 (scope to confirm, Q12, Q13), USR-08 | Lessons improve a Tender agent on the golden set without breaking it; admin approval enforced |
| Sprint 4 (≤ 1 week) | Contracting agent live in Contracting tab | Contracting agent(s) | Same as Sprint 2 |
| First production install | Running on the production server | DEP-02 on the production host, TLS, backups | US-14 passed; pen-test checklist |
| Later | Report and dashboard builder | BLD-01..19, USR-09, builder agent, script sandbox | 10 sample reports from management rebuilt in the builder and reconciled with the ERP to the cent; sandbox escape tests pass; US-15..20 pass |
| Later | More departments; cross-department orchestrator; SSO; learning extras | ORC-04, AUTH-06, MEM-12, MEM-13, department agents | Per sprint |

### 15. Success metrics (KPIs)

| KPI | Definition | Target | Measured from |
| --- | --- | --- | --- |
| Unapproved ERP writes | ERP documents created/changed by the app without an approved proposal | 0 | Audit vs. ERP |
| Privacy violations | Model calls without zero-retention enforcement/attestation | 0 | LLM gateway log |
| Data-entry time | Minutes per document, agent vs. manual | −50% | Timed samples per agent |
| First-time-right | Proposals approved without edit | ≥ 80% | Approvals |
| Hallucination flag rate | Flagged runs ÷ runs, per agent per week | ≤ 5% | Audit flags |
| Adoption | Weekly active users per live department | ≥ 3 of 5 | Sessions |
| Cost per document | USD per approved proposal | Tracked; no target until baseline | Usage |
| Cost per BOQ line | USD per BOQ line through BOQ to Tender (all child and internal runs) | Tracked; target after the first live run (Q25) | Usage per package |
| Suggested-item acceptance | Suggested ERP Items the engineer accepts ÷ suggestions shown | Tracked; no target until baseline | Run outputs |
| Breakdown edits | Breakdown lines edited or removed by the engineer before Push ÷ lines proposed | Tracked; no target until baseline | Output versions |
| Report figure accuracy | Report figures that differ from the ERP's own reports on spot checks | 0 | Monthly reconciliation with Finance |
| Report reuse | Saved reports and dashboards run in at least 2 different weeks ÷ saved ones | ≥ 60% after 3 months | Report run log |
| Time to a new report | Minutes from first request to first save | ≤ 30 min | Build sessions |
| AI cost of saved reports | Model cost of running saved reports and dashboards (excluding "Explain this") | $0 | Usage |
| Repeat corrections | Proposal edits or rejections that an active lesson or the user's preference already covers ÷ runs | ≤ 5% | Approvals + run memory log |
| Learning activity | Lessons activated per live agent per month | Tracked; no target until baseline | Skill books |
| Lesson quality | Approved lessons later rolled back or flagged wrong | ≤ 10% | Skill-book audit |
| Lesson approval time | Working days from submission to admin decision | ≤ 2 | Lesson queue |

### 16. Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Users approve without reading | Wrong data in the ERP (as drafts) | Evidence beside values, drafts only, rejection/flag metrics, department-head review of ERP drafts before submit |
| Prompt injection inside uploaded documents | Agent misled | Untrusted-content handling, tool allowlists, writes need approval, no outbound tools |
| ERP API changes on upgrade | Agents break | All ERP calls behind one gateway; integration tests against dev ERP |
| One-week sprints too short | Scope slips | Clear cut lines per sprint; platform done once |
| Two-person team availability | Delays | Documentation and skills keep context reusable |
| Report metric defined wrongly (e.g. which accounts make "revenue") | Plausible-looking but wrong figures reach management | Plain-language definitions confirmed by the user (BLD-10); standard ERPNext reports as sources with reconciliation; drill-down on every figure; golden set of reports reconciled with Finance |
| Heavy report queries or dashboard refreshes slow the ERP | ERP slow for all users | Row and query caps, timeouts and minimum refresh interval (BLD-17); aggregate in the ERP where possible |
| AI-written script misbehaves (unsafe code, prompt injection from ERP text) | Data leak or ERP harm | Sandbox with no network, files or write access; read-only gateway as the user; static check before preview and save; admin can view and disable any script (BLD-07, 08, 18) |
| Saved scripts break after an ERP upgrade or field change | Reports fail | Run errors are shown in plain words with "Fix with agent"; the admin sees failing reports; integration tests run on a sample of saved reports before an ERP upgrade |
| A wrong lesson is taught | Every user's runs of that agent go wrong | Admin approval after a test run; automatic checks; optional department check; runs list the lessons used; one-click rollback; flag-as-wrong from any run |
| Prompt injection writes itself into memory | Agent permanently misled | Memory written only by human action (MEM-11); documents stay untrusted data |
| Memory grows large or contradicts itself | Higher cost; inconsistent behaviour | Relevance filtering and token budget (MEM-10); conflict check at submission; stale-lesson review (MEM-13) |
| Admin becomes a bottleneck for lessons | Agents learn slowly; staff stop teaching | Lesson queue with notifications; approval-time KPI; test results ready before the admin opens the lesson; a second admin (Q2) |
| A personal preference is used to bypass a company rule | Inconsistent ERP data | Fixed precedence (MEM-09); preferences cannot override lessons or rules |
| Shared reports leak data beyond a viewer's permissions | Confidentiality breach | Sharing shares the script and layout only; every viewer runs it with their own ERP permissions (rule 8) |

### 17. Open questions

| # | Question | Owner | Needed by |
| --- | --- | --- | --- |
| Q1 | Seed the 12 proposed departments, or mirror the ERP's 31 (e.g. Technical Office, HSE, Legal, IT as tabs)? | Tarek | Sprint 1, day 2 |
| Q2 | Initial admins besides Tarek | Tarek | Sprint 1, day 2 |
| Q3 | Production server: on-premises or cloud, specs, domain for TLS, who operates it | Tarek | Before production |
| Q4 | Use a separate OpenRouter key for Co-worker for clean billing? (same key accepted for now) | Tarek | Before production |
| Q5 | Working week (Sun–Thu?) for availability targets and sprint days | Tarek | Now |
| Q6 | Which reports and dashboards does management use today, how are they produced, and which 5–10 should be the first samples (golden set)? | Tarek with management | Before the builder sprint |
| Q7 | Which release should the builder land in (after Sprint 3, or earlier)? | Tarek | Next roadmap review |
| Q8 | Scheduled reports need ERP reads when the user is not signed in. Accept a read-only ERP service user per report owner, or keep reports on demand only? | Tarek | Before BLD-16 |
| Q9 | How long are saved report editions kept? | Tarek | Before the builder sprint |
| Q10 | Which managers get the Build grant, and may they share reports outside the Management department? | Tarek | Before the builder sprint |
| Q11 | Sprint 2 is already full with the Tender agent. Keep memory core (MEM-01..11) in Sprint 2, or give it its own short platform sprint before Tender? **Answered (M-20): its own short sprint after Sprint 2 (now Sprint 3).** | Tarek | Answered |
| Q12 | Which departments want their own check before admin approval, and who does it (department head, senior engineer)? | Tarek | Before Sprint 2 |
| Q13 | Should some lessons apply across agents of a department (e.g. "our company abbreviations"), or always per agent? | Tarek | Before Sprint 2 |
| Q14 | Is the structured layout (app components) enough for management's screens, or do some need fully custom pages? Custom pages would run in an isolated frame and need more safety work. | Tarek with management | Before the builder sprint |
| Q15 | Which data libraries may scripts use (e.g. pandas)? Each adds memory use and review effort. | Tarek | Builder technical design |
| Q16 | Six Tender agents plus memory will not fit in one week. Split Tender over two sprints (T1, T3, T4 first; then T2, T5, T6)? **Answered (M-19): no, all six stay in Sprint 2; the risk is recorded in doc 04 and doc 05 has a cut line.** | Tarek | Answered |
| Q17 | Work Item Templates are live as soon as they are created. **Answered (M-32): no marking.** How do we mark AI-created ones until an engineer verifies them (a "verified" check or status on the template, which is an ERP change)? | Tarek | Before T4 |
| Q18 | Where should prices land: rates on template lines, rates on the Tender's resource lines, or both? **Answered (M-29): on the Tender's own resource rows; templates stay at rate 0.** The contracting API has no method to set them yet, so a new method is needed (ERP change). | Tarek | Method: before T5 writes |
| Q19 | **Answered (M-41, M-44, M-45).** Pricing rules: which documents count (Purchase Invoices only, or Purchase Orders and Supplier Quotations too), how old a price may be, which one to pick (last, lowest, average), and per project or company-wide? | Tarek with the Tender team | Before T5 |
| Q20 | Golden set: 3–5 real client BOQs (Excel, ODS, PDF) with the engineer-approved mapping, breakdown and prices. **Answered (M-21): Tarek supplies them during Sprint 2; development starts on the contracting-hub sample.** | Tarek with the Tender team | Ongoing, first extra by Sprint 2 day 3 |
| Q21 | **Rule part answered (M-51): keep BR-03 strict for every agent; starting models in M-48..M-50.** Zero retention and no training (BR-03): how it limits model choice and cost, and how strictly to apply it per agent. To be discussed with model selection. | Tarek | Model selection, before Sprint 2 |
| Q22 | How long does a run wait for the user to answer an agent's question before it expires? Proposed default: 24 hours, admin-configurable. **Answered (M-16): 24 hours, admin-configurable.** | Tarek | Answered |
| Q23 | Does the run cost cap (default $0.50) apply to the whole thread of a run, including revisions after chat, or to each turn? Proposed default: to each turn; monthly budgets still apply to everything. **Answered (M-16): each turn; monthly budgets still apply to everything.** | Tarek | Answered |
| Q24 | Reuse the contracting-hub parser, template matching and title rules as the base for T1–T3 (port with tests), instead of writing them again? Proposed: yes. | Tarek | Sprint 2 day 2 |
| Q25 | What cost per BOQ line and per BOQ is acceptable? To set after the first full run. | Tarek | After the first full run |
| Q26 | Is the QTO tolerance set **per trade** as well as per run, or only per run? (Per run, default 0%, is decided: M-79.) **Answered (M-82): both. The tolerance is a run setting and can also be set per trade.** | Tarek | Answered |
| Q27 | Confirm the per-stage verifiers, the +/-15% rate benchmark, RateObservations and the per-line audit record (§8.20). Proposals only. **Answered (M-82): yes, confirmed.** | Tarek | Answered |
| Q28 | Confirm the drawing order for QTO: DWG/DXF and vector PDF first, scans last. Proposal only. **Answered (M-82): okay, confirmed.** | Tarek | Answered |
| Q29 | The free OpenRouter model for meaning-matching (FR-BKD-01) conflicts with M-51 (no free models). Confirm the exception is limited to matching on non-confidential names, or pick a paid cheap model. **Answered (M-81, M-83): no free model; matching and generation both use DeepSeek (`deepseek-v4-flash-0731` for matching).** | Tarek | Answered |

### 18. Traceability matrix

| BR | FRs | NFRs | Stories | Release |
| --- | --- | --- | --- | --- |
| BR-01 | AUTH-01..06 | NFR-01 | US-01 | S1 |
| BR-02 | AGT-02, ORC-02, APR-01..06, USR-03, GAT-01..02, LRN-06, BKD-05, QTO-06 | NFR-01 | US-07, US-08 | S1–S2 |
| BR-03 | MDL-02, MDL-03, AUD-05, MON-02, INV-02 (embeddings through the gateway) | NFR-02, NFR-03 | US-05 | S1–S2 |
| BR-04 | DEPT-01..04, SHELL-03, ORC-01 | — | US-03 | S1 |
| BR-05 | USR-01..07, DEPT-04, SET-* | NFR-01 | US-04 | S1 |
| BR-06 | AGT-01, MDL-01..07, ORC-03 | — | US-05 | S1–S2 |
| BR-07 | USE-01..05, MDL-04, MDL-05, LRN-01..05, LRN-10, BKD-01..04, BKD-07..08 | NFR-12 | US-09, US-10 | S1–S2 |
| BR-08 | AGT-03, AGT-13, AUD-01..06, APR-05, GAT-02, LRN-07, BKD-06, BKD-10, VER-01..03, QTO-02, QTO-03, QTO-07 | NFR-08 | US-11, US-30 | S1–S2 |
| BR-09 | SHELL-01..06, AGT-04, AGT-09..12, AGT-15 | NFR-09, NFR-10 | US-02, US-06, US-29, US-30, US-32, US-35 | S1–S2 |
| BR-10 | SET-01, DEP-01..03 | NFR-11 | US-12, US-14 | S1 |
| BR-11 | AGT-05, AGT-06, INV-01, INV-02 | — | US-06, US-36 | S1–S2 |
| BR-12 | AUTH-02..04, MON-01..03, DEP-03, USR-07 | NFR-01..08 | US-13 | S1 |
| BR-13 | AGT-07, DEPT-02, roadmap §13, AGT-14..17, PRC-07, INV-01..06, BKD-03, QTO-01, QTO-05 | — | US-31..38 | S1–Later |
| BR-14 | BLD-01..19, USR-09 | NFR-01, NFR-02, NFR-08, NFR-10 | US-15..20 | Later |
| BR-15 | MEM-01..13, USR-08, BLD-19, LRN-07..08, BKD-09 | NFR-02, NFR-03, NFR-08 | US-21..28 | S2–Later |

### 19. Glossary

| Term | Meaning |
| --- | --- |
| Agent | A code-defined AI worker that performs one department task with defined inputs, outputs and tools |
| Orchestrator | A department's coordinating agent that routes chat requests to that department's agents |
| Run | One execution of an agent or orchestrator, with its inputs, AI calls, outputs and proposals |
| Proposed action | A create/update the agent wants to make in the ERP; executed only after the runner approves |
| Zero data retention (ZDR) | Provider guarantee that prompts and responses are not stored after the response |
| Golden set | Real sample inputs with known-correct outputs used to measure an agent's accuracy |
| Payload / metadata | Payload = prompts, responses, files (short retention); metadata = who, what, when, cost, decision (long retention) |
| Personal preference | Something one user asked an agent to remember; applies only to that user's runs |
| Lesson | Company know-how taught to an agent by staff, tested and approved by the admin before it is used; applies to all users of that agent |
| Skill book | The versioned set of an agent's active lessons |
| Work Item Template (V2) | The ERP's standard costing for one unit of a work item, broken down into materials, labour, subcontract and equipment with a quantity and rate per unit |
| Breakdown | The split of a BOQ line into those four parts, with quantities for the line's full quantity |
| Builder agent | The agent that writes a report's or dashboard's data script and layout with the user; not used when a saved one runs |
| Data script | The saved Python code that fetches and calculates a report's data through the read-only ERP client, run in the sandbox |
| Layout | The saved description of a report's or dashboard's screen, drawn by the app from its own components |
| Sandbox | An isolated process with no network, files or write access in which data scripts run |
| Edition | A report's result for one period, saved as issued |
| BOQ to Tender (T6) | The pipeline that runs the parser, the breakdown engineer and pricing as child runs and shows one package of cards, one per BOQ line |
| Child run | A run of another agent started by an agent or the pipeline for the same user, with its own cost, audit and proposals |
| Internal agent | An agent with no card of its own that a visible agent calls: item retrieval, consistency reviewer, librarian, indexer |
| Internet price search | An engineer-started web search for one item's market price; only the item name and unit are sent; results are references with their page link |
| Tender rate | A rate of a resource Item on an earlier Tender, used as a price source for labour, equipment and subcontract |
| Item retrieval | Search of real ERP Items for what a model suggested; the model judges, code verifies, the engineer accepts |
| Consistency reviewer | The internal agent that makes similar BOQ items' breakdowns near-similar and lists every change |
| Breakdown style | Per item: self implementation or subcontract; a lean, not a rule |
| Inventory | A department's typed reference documents (price lists, past breakdowns, rate analyses, specifications, quotations) retrieved by the librarian; not memory |
| Librarian | The internal agent that finds relevant Inventory passages with embeddings and a model judge |
| Precedent | A template the engineer approved and pushed, stored in the Inventory as `approved_breakdown` |
| Pricing reader | The read-only ERP service account T5 uses for purchases, rates and contracts |
| Package | The result of BOQ to Tender: its steps, counts and the cards the engineer reviews |
