# Problem Definition: Friends Co-worker — Sprint 1: Platform Skeleton

Nov 16, 2026 · Tarek Mohamed

> Part of: [02 BRD & PRD](02-brd-prd.md) · Next: [03 Technical Design, Sprint 1](03-technical-design-sprint-1.md)

## 1. Problem statement and impact

Friends departments enter most of their ERPNext data by hand from PDFs, scans, photos and Excel sheets: client BOQs, subcontracts, invoices and quotations. This is slow, and the quality depends on who types it. AI can read these documents and prepare the ERP entries. The first attempt, contracting-hub, proved this for one department. But every new AI tool built the same way would rebuild login, ERP access, security, cost control and audit from scratch, and none of them would be governed in one place.

Sprint 1 builds the **shared platform** that every department agent will run on. It covers the login, the department tabs, user and access management, the agent framework with its settings, human approval of every ERP change, usage and cost tracking, and the audit of AI responses. Sprints 2 and 3 can then focus only on the Tender and Contracting agents' business logic.

**User story.** As a Friends employee, I want one internal app where I sign in with my ERPNext account and find my department's AI agents, so that I can prepare ERP entries faster. Nothing reaches the ERP until I approve it. As the system admin, I want to control who uses which agent, which AI model each agent uses, and what it costs.

**Impact if unsolved:**

- **Duplicated effort.** Each department agent would re-implement security and ERP access, with different quality.
- **Risk to confidential data.** Without one enforced rule, an agent or a person could send company data to a provider that keeps it or trains on it.
- **AI writes with no human check.** Unreviewed AI output could reach the ERP, with no trail of who approved it or what the model said.
- **Uncontrolled AI spend.** Cost would be invisible per department and per agent.

## 2. How it works today

The only AI tool in use covers one department and runs on free models that do not guarantee data privacy. The ERP side is ready to be integrated. Measured on 16 Nov 2026, read-only.

| Area | Finding | Evidence |
| --- | --- | --- |
| Existing AI tool | contracting-hub reads scanned contracts and BOQs and writes ERP drafts for the Contracting department only. It has no git commits. | `/home/frappe/contracting-hub`; FastAPI + React 18/Ant Design, ERP-login session pass-through, OpenAI Agents SDK through OpenRouter |
| Models in use | Two of the hub's extraction models are **free** OpenRouter models (minimax, nemotron). Free endpoints generally log prompts or train on them. One paid model (DeepSeek) was the only one that read rotated BOQs correctly. | hub `.env` and project notes, 20 Oct 2026 |
| SDK telemetry | The hub disables the Agents SDK tracing, which would otherwise send traces to OpenAI. | `intake/llm.py: set_tracing_disabled(True)` |
| ERP | Frappe v14 / ERPNext site1.local, 42 enabled system users. The contracting app exposes a 43-method external API (`contracting/api/external/v1.py`). | DB count; code |
| ERP session | `session_expiry` = 60:00, so an ERP login lasts 60 hours. | System Settings |
| ERP departments | 31 Friends departments in the ERP, including Tendering, Contracting, Accounting, Treasury, Procurement, Warehouse, Planning, Cost Control, Civil & Arch Tech Office, MEP Tech Office, HSE, Legal, IT, Document Control and Projects. | `Department` doctype |
| Branding | The Friends logo (navy and gold) is stored in the ERP's Navbar Settings. | `/private/files/friends logo.jpg` |
| USD→EGP | The ERP has a Currency Exchange record at 47.1254. | `Currency Exchange` |
| Dev/test VM (same VM as ERPNext; **development and testing only**) | 4 CPU and 9.5 GB RAM, about 3.3 GB free. Disk 116 GB, 22 GB free (81% used). No Docker, no PostgreSQL, no sudo, and services stop at logout (linger off). | `nproc`, `free`, `df`, `loginctl` |
| Database access on the dev VM | The ERP's MariaDB is running, but the only account available can access just the ERP site's own database, so we can't create a new database there. | `SHOW GRANTS` |
| Ports in use | 3000, 8000, 8100 (hub), 5173 (hub dev), 9000, 11000, 13000, 6379 and a few others. | `ss -ltn` |

## 3. Gaps and decisions

| # | Gap or question | Decision (16 Nov 2026, Tarek) |
| --- | --- | --- |
| G1 | New app or extend contracting-hub | **New app**, "Friends Co-worker", in its own folder and repo. It reuses the hub's patterns: ERPNext login and OpenRouter. |
| G2 | Login | **ERPNext credentials.** Every ERP call runs as the signed-in user, so an agent can never do more than that user can do in the ERP. Single sign-on comes later. |
| G3 | What may the AI do alone? | Reads within the user's ERP permissions need no approval. **Every create or update is a proposed action** that the user who ran the agent approves. Agents create **Drafts only**: never submit, cancel or delete. This applies to orchestrators too. |
| G4 | Notifications | None. The person who runs the agent approves in the app. |
| G5 | Data confidentiality | **All company data is confidential.** Every model call must go to providers with **zero data retention and no training**. No masking and no local model. Models without that guarantee are blocked; this excludes most free models. |
| G6 | Departments | **All departments** get a tab now, as blank pages until their agents arrive. Departments are data the admin can add to. |
| G7 | Users | About 5 per department to start, and growing. A user may belong to several departments. |
| G8 | Admin | The admin manages tab access, who can run which agent, who can approve, budgets, and turning users on or off. |
| G9 | Model settings per agent | Model, provider/base URL and key can be set per agent, with any OpenAI-compatible endpoint allowed. **Admin only**; keys encrypted. |
| G10 | Cost | Recorded in **USD**, also shown in EGP at an admin-set rate. Monthly budgets per agent and department: alert at 80%, hard stop at 100%. |
| G11 | Monitoring | Usage metrics, plus an **audit log of AI responses** so hallucinations can be reviewed. AI prompt and response payloads kept **7 days** (admin can change this). Langfuse and Sentry-style tooling: yes. |
| G12 | Orchestration | One orchestrator **per department** now. A separate cross-department orchestrator comes later. |
| G13 | Inputs | PDF (text and scanned), images and Excel sheets. |
| G14 | Hosting | This VM is for **development and testing only**. Production runs on **other machines**, so the app ships as a portable package (Docker Compose) that can be installed on any Linux server. The ERP instance it connects to is a setting the system admin can change. |
| G18 | Database | **PostgreSQL**, the same engine in development and production. On the dev VM it runs inside the app's Python environment (`pgserver`, no admin needed). |
| G15 | Languages | Arabic (right-to-left) and English, switchable. |
| G16 | Sprint and team | Sprints of at most 1 week. Team: Tarek (product owner, tester) and Claude (build). |
| G17 | Documents | English Markdown in the app's own folder, plus reusable skills for later sprints and products. |

## 4. Target outcome

At the end of Sprint 1 a user can:
- sign in with their ERPNext account;
- see the department tabs they have access to (blank pages for now);
- run one **platform test agent** on a PDF, image or Excel file;
- review its answer and the raw AI response;
- approve one proposed ERP Draft (a ToDo), which is then created in the ERP under their own name.

The admin can:
- manage users, departments and access;
- configure model connections and per-agent models;
- set budgets;
- see tokens and cost in USD and EGP;
- browse the audit log of every AI call.

The Tender and Contracting agents in Sprints 2 and 3 plug into this without platform changes.

```mermaid
flowchart LR
  U["Employee<br/>(ERPNext login)"] --> T["Department tab"]
  T --> O["Department orchestrator<br/>(chat)"]
  T --> A["Agent task card<br/>(form + files)"]
  O --> A
  A -->|reads, as the user| ERP[("ERPNext")]
  A -->|model calls, zero-retention only| M["OpenRouter"]
  A --> P["Proposed action<br/>(Draft only)"]
  P -->|user approves| X["Executor"] -->|as the user| ERP
  A -.-> L["Audit + usage + cost"]
  ADM["Admin"] -.->|users, access, models, budgets| T
```

## 5. Scope

**In scope (Sprint 1):**
- the app skeleton and design: Friends branding, Arabic/English, responsive layout;
- login with ERPNext and server-side sessions;
- one page per department (all departments, blank);
- user management and access grants (admin only);
- departments administration;
- the agent registry, per-agent settings page and model connections, with zero-retention enforcement and encrypted keys;
- the department orchestrator framework;
- proposed actions and the approval inbox;
- run history and the audit log of AI prompts and responses, with hallucination flags;
- usage and cost dashboard (USD/EGP) and budgets;
- system settings: ERP connection, retention, exchange rate, upload limits, branding;
- health page;
- one platform test agent proving the end-to-end path;
- dev/test deployment on this VM;
- a portable production package (Docker Compose) for other servers;
- automated tests and a demo.

**Out of scope:**

| Item | Where it goes |
| --- | --- |
| Tender agent | Sprint 2 |
| Contracting agent | Sprint 3 |
| Agents for other departments | Later sprints, one agent spec each |
| Editing a proposal before approving it | Sprint 2 (first real data-entry agent) |
| Cross-department orchestrator | Later |
| Single sign-on (Google/Microsoft) | Later |
| Email/WhatsApp input, notifications | Later / not needed |
| Running Langfuse and the error tracker | Included as an optional part of the production package. Not run on the dev VM (3.3 GB free, no Docker). Sprint 1 ships the hooks and the in-app audit. |
| First production installation on a production server, with TLS | After the Sprint 1 demo, once a server is available |

## 6. Definition of Done

- [ ] A user signs in with ERPNext credentials and sees only the departments they are granted. An ERP account that has not been granted access sees a "no access yet" page.
- [ ] All department tabs exist, in Arabic and English, with right-to-left layout correct, and work at phone width.
- [ ] The admin can manage users, grants, departments, agents, model connections, budgets and system settings. Non-admins get 403 from every admin endpoint.
- [ ] Every model call carries the zero-retention/no-training provider flags, verified by an automated test and by inspecting a real call. A connection without that guarantee cannot be selected.
- [ ] The platform test agent runs on a PDF (text), a scanned PDF, an image and an Excel file. It reads the ERP as the user and proposes a ToDo Draft. After approval the ToDo exists in the ERP, owned by that user.
- [ ] No code path can write to the ERP without an approved proposal. Submit, cancel and delete are refused by the ERP gateway. Each rule has a test.
- [ ] Tokens, cost (USD and EGP), latency and status are recorded for every model call and shown per agent, department, user and model. A budget at 100% blocks the next call.
- [ ] The audit page shows each run's input file, output, and the full AI prompts and responses. Users can flag a response as incorrect or hallucinated. Payloads are purged after the retention period, while metadata stays.
- [ ] API keys and ERP sessions are encrypted at rest and never shown or logged. Admin configuration changes are written to the audit log.
- [ ] The app runs on the dev VM on port 8200 from a launcher script (PostgreSQL via `pgserver`), and the automated tests pass.
- [ ] Production package ready: Docker images, `docker-compose.yml` (app, worker, PostgreSQL, Redis, web server, optional observability), `.env.example` and an install guide. It is checked on a Docker-capable machine if one is available in Sprint 1, otherwise at the first production install.
- [ ] Demo done. The README covers how to run it in development, how to install it on a production server, and how to point it at another ERP.

## 7. Success metrics

| Metric | How measured | Target | Baseline |
| --- | --- | --- | --- |
| ERP writes without an approved proposal | audit log vs. ERP owner/creation | 0 | — |
| Model calls without zero-retention guarantee | LLM gateway log | 0 | hub today: free models in use |
| Cost visibility | share of model calls with recorded cost | 100% | none centrally |
| Time to add a new agent to a department | dev hours for a new agent (Sprint 2/3) | platform changes = 0; agent only | unmeasured |
| Adoption after Sprint 3 | weekly active users per department | ≥ 3 of 5 in Tender and Contracting | 0 |
| Data-entry time per document (Sprints 2–3) | stopwatch on 5 real documents, manual vs. agent | −50% | unmeasured; measure in Sprint 2 |

## 8. Constraints and assumptions

| # | Constraint or assumption | Consequence |
| --- | --- | --- |
| C1 | Dev VM: no sudo, no Docker, no system PostgreSQL | Development runs natively: Python environment, PostgreSQL through `pgserver`, the app's own Redis process, and a launcher script. Production uses Docker Compose on another machine. |
| C2 | Dev VM: 3.3 GB RAM free next to ERPNext | Dev app budget around 600 MB. Langfuse v3 (needs ClickHouse) and error-tracker servers run only on a production host with enough memory. |
| C3 | Dev VM: 22 GB disk free | Uploads purged with payload retention (7 days); upload size limit. |
| C5 | Production host not chosen yet | The design states minimum specs: about 4 vCPU and 8 GB RAM for the core, 16 GB with Langfuse. |
| C4 | Same OpenRouter key as contracting-hub | Usage is separated in-app by agent and department. A separate key is recommended later for clean billing. |
| A1 | Production ERP is Frappe v14 with the same login API as site1.local | Staging check before go-live. |
| A2 | A basic ERP user can create a ToDo | Used by the test agent. Staging check. |

## 9. Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| One week is too short for the full platform | High | Medium | Admin pages kept simple (tables and forms). Day-by-day plan with a cut line: dashboards before polish. |
| Zero-retention rule leaves too few capable vision models | Medium | High | Check the OpenRouter zero-retention list on day 1 (S1). The hub's paid DeepSeek model is the first candidate. |
| Dev VM memory pressure slows the dev/test ERP | Medium | Medium | Two workers and a health page showing RAM. Production runs on its own host. |
| Dev processes die at logout (linger off) | High | Low | The launcher script restarts them. Dev only; production uses Docker restart policies. |
| Package never tested on a real Docker host before go-live | Medium | Medium | Use any Docker-capable machine (even a laptop) during Sprint 1. Otherwise budget half a day at the first install. |
| Users treat AI output as correct | Medium | High | Evidence shown next to values, approval required, hallucination flags tracked per agent. |

## 10. Open questions and next steps

| # | Question | Owner | Needed by |
| --- | --- | --- | --- |
| Q1 | Is there a Docker-capable machine (server or laptop) to test the production package during Sprint 1? | Tarek | Day 4 |
| Q2 | Seed tabs from my 12-department list or from the ERP's 31 departments (e.g. separate Technical Office, HSE, Legal, IT tabs)? | Tarek | Day 2 |
| Q3 | Who are the initial admins besides you? | Tarek | Day 2 |
| Q4 | Production server (on-premises or cloud, specs, who administers it), production ERP URL and version, domain name for TLS | Tarek | Before production |
| Q5 | Sprint 1 start date and working days (Sun–Thu?) | Tarek | Now |

Next steps:
1. Approve this document, the BRD/PRD and the technical design.
2. Run staging checks S1 and S2 (OpenRouter zero retention and cost reporting).
3. Build Sprint 1 per the technical design's day plan.
4. Start the Sprint 2 problem definition and the Tender agent spec (`ai-agent-spec`) during Sprint 1's demo week, with real sample files.
