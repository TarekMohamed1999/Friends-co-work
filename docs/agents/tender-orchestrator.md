# Agent Spec: Tender — T6 Tender orchestrator

Nov 17, 2026 · Tarek Mohamed · Status: approved (M-54) · Slug `tender.boq_to_tender` for the pipeline (built Sprint 2 day 5); `tender.orchestrator` stays the department chat (not yet built) · Part of [04 Problem Definition, Sprint 2](../04-problem-definition-sprint-2.md)

## 1. Purpose

Take a BOQ file and a Tender and run T1 → T2/T3 → T5 in order, then present one review package. It is also the Tender tab's chat: a request in plain words is routed to the right agent. It has no ERP tools of its own.

## 2. Users and trigger

| Who runs it | When | From where | Required grants |
| --- | --- | --- | --- |
| Tender engineer | A new BOQ, or a question about what the agents can do | Tender tab chat, or the "BOQ to Tender" card | Run on `tender.orchestrator` and on each agent it calls (it can call only what the user may run) |

## 3. Inputs

| Input | Format | Limits | Required | Notes |
| --- | --- | --- | --- | --- |
| BOQ file | As T1 | As T1 | For the package flow | Passed to child runs by reference to the orchestrator's run files |
| Tender | ERP Tender name | One | For the package flow | |
| Chat message | Text | Last 20 messages kept | For chat | |

## 4. Outputs

| Output | Type | Fields | Evidence required |
| --- | --- | --- | --- |
| Review package | One screen | Each BOQ line with template match, breakdown, prices, suppliers and flags; totals; open questions | Each part links to the child run and its evidence |
| Child runs | Runs | Each agent's own cost, audit and proposals | n/a |
| Chat reply | Text | A short summary and links to results | The child run it came from |

## 5. Steps

| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Understand the request | Model | Routes to an agent tool; with no runnable agent for the request, says so |
| 2 | Run T1 | Child run | The lines |
| 3 | Run T2 | Child run | Matches, titles, then **the breakdown style question for each item (self implementation or subcontract, M-66/M-67)**, with items shown live as they are done, then breakdowns; the style can be given on the BOQ to Tender form, otherwise T2 asks and the question shows on the package page |
| 4 | Run T3 for lines with none | Child run | Titles |
| 5 | Run T5 | Child run | Prices |
| 6 | Assemble | Code | The package from the child runs' outputs; no model rewriting of numbers |
| 7 | Review | Human | Edit, answer questions, approve per line or in bulk |
| 8 | Push templates, then add to the Tender | Human actions | The **Push** buttons create the templates (M-33, M-34, with a confirmation, M-36). Then **one button, "Add all to Tender"** (tentative, M-36), adds every BOQ line that now has a template with a single `add_boq_lines` call after a confirmation; lines without a template are reported and left out, as the ERP does |

## 6. Tools

| Tool | Kind | System | Approval |
| --- | --- | --- | --- |
| `run_boq_parser`, `run_breakdown_engineer`, `run_item_summariser`, `run_pricing` | Child run (each agent as a tool) | Platform | Each agent's own rules |
| `run_template_pusher` | Child run that creates proposals | Platform | The package approval |
| `ask_user`, `update_plan` | Read | Platform | The user's answer |

No write tools on the ERP; one read, the Tender list, with no amounts (M-65).

> **Chat built (M-64, Nov 17):** the chat is a separate model-loop agent `tender.orchestrator` (`agents/departments/tender/chat.py`); the pipeline is `tender.boq_to_tender`. One message is one run (cap 0.05 USD, 6 turns). Tools: `find_tenders` (M-65: one ERP read, `list_tenders` as the user; name, project, status, version, last changed; never amounts), `list_agents`, `start_agent` (starts the user's own run right away, attached file copied), `recent_runs`, `run_report` (whitelisted: status, summary, answer line, pipeline counts; never prices or documents). API: `POST /departments/{slug}/chat`, `GET /conversations`, `GET /conversations/{id}`. 409 with no model call when nothing is runnable; the admin must switch the chat on with a model.

> **Build order (M-53):** the "BOQ to Tender" card and the review screen come first; the department **chat is built last** and is the first thing dropped if time runs short. Corrections work without it (inline edits on the review screen and the agent page's correction chat, M-15).

## 7. Human approval points

One package screen; **approval is per line** (M-52): each line has its own approved mark, and a **"select all without flags"** action ticks every line that has no open flag, so clean lines are quick and the time goes to the flagged ones. **Push approved** and **Add all to Tender** act on the ticked lines only. Approved marks are saved with the result, so a review can be left and continued later. Any ERP write is still its own proposal that runs only after this approval. A question from any child run appears on this screen. A correction typed in chat produces a new version of the affected part, withdraws the old proposals, and is stored as feedback.

## 8. Model selection

| Step | Model | Capabilities needed | Privacy | Est. tokens in/out | Est. USD per run |
| --- | --- | --- | --- | --- | --- |
| 1 Routing | A small, cheap model | Tool calling | ZDR, no training | About 2k in / 0.2k out per message (assumption) | Under $0.01 per message (assumption) |

Platform overhead of routing must stay at or under 10% of agent spend (NFR-12).

Starting model (M-48, to confirm on the golden set): **DeepSeek** for the chat routing (a cheap variant, for example `deepseek/deepseek-v4-flash-0731`, $0.06 / $0.18).

## 9. Data sensitivity

The chat and file references only; document text stays with the child runs.

## 10. Prompts

Preamble plus: you only route and summarise; you never produce numbers or ERP values yourself; call an agent tool when the request matches one; otherwise explain what the agents can do. Prompt version `t6-1`.

## 11. Failure modes

| Failure | Detection | Behaviour |
| --- | --- | --- |
| A child run fails | Child status | The package shows the failed step and lets the user re-run just that step |
| A child run waits for an answer | Child status `waiting` | The package shows the question; the run expires after 24 hours (M-16) |
| The user cannot run one of the agents | Grant check | Those steps are left out and the package says which |
| Budget block in a child | Child status `blocked` | The package stops at that step with the plain message |

## 12. Evaluation

End to end on the golden BOQs: time from upload to approval, number of edits, and whether the approved package equals the engineer's result. Threshold: as T1, T2 and T5 individually; routing correct on a list of 20 sample requests.

## 13. Monitoring

Child-run cost per BOQ line; routing share of cost; share of packages approved without edits.

## 14. Acceptance criteria

- [ ] The full chain runs from one BOQ and one Tender to a review package.
- [ ] The orchestrator makes no ERP read or write itself (test).
- [ ] Each child run has its own cost, audit and proposals.
- [ ] A user who can run only some agents gets a package with the rest clearly left out.
- [ ] With no runnable agents the chat is disabled and no model call is made (Sprint 1 design).

## 15. Open questions

Whether the chat and the package are one screen or two; how the review screen shows 500 lines usably on a phone (design question for Sprint 2 design).
