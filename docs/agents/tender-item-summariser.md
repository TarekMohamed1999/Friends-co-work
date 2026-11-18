# Agent Spec: Tender — T3 BOQ item summariser

Nov 17, 2026 · Tarek Mohamed · Status: approved (M-54) · Slug `tender.item_summariser` · Part of [04 Problem Definition, Sprint 2](../04-problem-definition-sprint-2.md)

## 1. Purpose

For a BOQ line that has no Work Item Template, propose the template's title, unit, category and general description, following the agreed template rules, so the library stays consistent.

## 2. Users and trigger

| Who runs it | When | From where | Required grants |
| --- | --- | --- | --- |
| Tender engineer | T2 reports lines with no template | Agent card, or child run of T6 | Run on `tender.item_summariser` |

## 3. Inputs

| Input | Format | Limits | Required | Notes |
| --- | --- | --- | --- | --- |
| Unmatched BOQ lines | List from T1/T2 | Up to 200 per run | Yes | Number, full description, `parent_text` for sub-items (it holds the spec the sub-item lacks), unit |

## 4. Outputs

| Output | Type | Fields | Evidence required |
| --- | --- | --- | --- |
| Proposed template | Per line | `template_name` (Arabic, one line, at most 120 characters), `uom`, `category`, `description` (general, not project-specific) | Every number in the name found in the BOQ text, shown beside it |
| Duplicate warning | Per line | Existing template names that are near-identical | The existing names |
| Rule flags | Per line | Words not in the source, project-specific wording found, length over the limit | The offending words |

## 5. Steps

| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Clean the text | Code | Remove the measure prefix, drawing and project codes, boilerplate clauses (port of hub `template_summary`) |
| 2 | Draft the title and description | Model | Rules of `backend/app/agents/departments/tender/template_rules.md`: keep the work, material, element and every specification; expand abbreviations; Western digits |
| 3 | Check | Code | Every number appears in the source; no word outside the source (flagged for review); at most 120 characters; the ERP code `WI-` + name fits 140 |
| 4 | Retry or shorten | Model | One retry with the failed checks named; never drop a number to fit |
| 5 | Find duplicates | Code | Normalised comparison against existing template names; near matches are warnings, and a close match becomes a question (reuse or new) |

### To-do list shape (FR-AGT-10, M-60)

The agent is code-driven, so the platform writes its to-do list: the agent declares these items (`plan_steps`, English and Arabic), the engine shows the list before work starts, the agent moves it forward with `ctx.plan_to(i)`, and the engine marks every item done when the output is ready. A run waiting for an answer keeps its list.

1. Read the BOQ lines and the ERP templates
2. Write a title for each line
3. Check the title rules and near-duplicates (ask when needed)
4. Prepare the result

## 6. Tools

| Tool | Kind | System + endpoint | Approval |
| --- | --- | --- | --- |
| `list_templates` | Read | `list_work_item_templates` | None |
| `read_uoms` | Read | ERP UOM | None |
| `ask_user`, `update_plan` | Read | Platform | The user's answer |

No write tools; titles go to T4 after approval.

## 7. Human approval points

A table of BOQ text, proposed title, unit, category, description and flags. The engineer edits any field. A title that fails a hard check (number missing, too long) cannot be approved until fixed. T3 also runs as a helper that T2 calls to get the title for a line with no template (M-34). The Push buttons that create the template in the ERP (the pusher, T4, M-33) sit on the screen that shows the title **together with T2's breakdown**; see [tender-template-pusher.md](tender-template-pusher.md).

## 8. Model selection

| Step | Model | Capabilities needed | Privacy | Est. tokens in/out | Est. USD per run |
| --- | --- | --- | --- | --- | --- |
| 2 Draft | From the golden set (Q21) | Arabic, structured output | ZDR, no training | About 1k in / 0.3k out per line (assumption) | Unmeasured |

Starting model (M-48, to confirm on the golden set): **MiniMax if it is cheaper than DeepSeek** (`minimax/minimax-m3.1-flash`). On catalogue prices the two are about equal for short Arabic titles, so accuracy on the golden set decides.

## 9. Data sensitivity

BOQ descriptions only; no prices.

## 10. Prompts

Platform preamble plus the rules file included verbatim as the task rules; examples taken from the rules file. Prompt version `t3-1`.

## 11. Failure modes

| Failure | Detection | Behaviour |
| --- | --- | --- |
| Number missing or changed in the title | Number check | Retry once, then flag as "cannot approve until fixed" |
| Title over 120 characters | Length check | Retry shorter; flag if still over |
| Near-duplicate exists | Name comparison | Question: reuse the existing template or create a new one |

## 12. Evaluation

Golden set: the 311 production templates exported on 20 Oct 2026 hold the engineers' own titles, but not the BOQ text each came from; pairs of BOQ text and approved title must be collected with the golden BOQs (Q20). Until then the hard checks are the main test. Metrics: rule pass rate (code-checked), exact or near-exact agreement with the engineer's title, duplicate catch rate. Threshold: 100% on hard checks; at least 90% accepted by engineers without edit (to confirm).

## 13. Monitoring

Quality tab; count of titles edited by the engineer.

## 14. Acceptance criteria

- [ ] Every proposed title passes the hard checks or is blocked from approval.
- [ ] No title longer than 120 characters; no number added or changed.
- [ ] Near-duplicates produce a question, not a silent second template.
- [ ] No ERP write by this agent.

## 15. Open questions

Q24 reuse of the hub's summariser and rules; category list source (ERP categories) to confirm. Settled: title rules (M-30), ask on near-duplicates (M-31).
