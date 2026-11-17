# Agent Spec: Tender — T4 Template pusher

Nov 17, 2026 · Tarek Mohamed · Status: approved (M-54), **a button on the template results screen, not an agent (M-33, M-34)** · Slug `tender.template_pusher` · Part of [04 Problem Definition, Sprint 2](../04-problem-definition-sprint-2.md)

## 1. Purpose

> **Design change (M-33):** the pusher is **not a separate agent card or run.** It is the push action on the results screen that shows T2's proposed templates (title from T3, plus the breakdown; M-34): a **Push** button on each template row, and a **Push approved** button for all the rows the engineer has approved. The sections below describe the writes it makes; where they say "agent" or "child run", read "the push action". Open: see section 15.

After the engineer approves titles and breakdowns, create the missing Work Item Templates and resource items in the ERP and then add the BOQ lines to the Tender. This is the only Tender agent that writes, and it writes only what a person approved.

## 2. Users and trigger

| Who runs it | When | From where | Required grants |
| --- | --- | --- | --- |
| Tender engineer | After reviewing T2/T3 results | The review screen's "prepare ERP changes" action, or child run of T6 | Run and **Approve** on `tender.template_pusher`; also needs ERP create rights on Work Item Template V2 and Item |

## 3. Inputs

| Input | Format | Limits | Required | Notes |
| --- | --- | --- | --- | --- |
| Approved titles and breakdowns | From the review screen (by reference to the runs) | Up to 200 templates | Yes | The approved version only |
| Tender | ERP Tender name | One | Yes | Target of the lines |
| Mode | `with breakdown` (default) or `name only` | One | Yes | A line that has an accepted breakdown (copied or suggested by T2) is created **with its breakdown** by `create_work_item_template`, with **rate 0 on every line, permanently**: a template is never priced, because every Tender has its own prices (M-29); the ERP accepts a zero rate. `name only` (`create_work_item_template_draft`) is used only for a line with no breakdown at all |

## 4. Outputs

| Output | Type | Fields | Evidence required |
| --- | --- | --- | --- |
| Proposals | One per ERP write | Resource items to create, templates to create, then the `add_boq_lines` call | Readable preview of each; the source line and the approving run |
| Result | Per proposal after approval | Created or reused names, errors | The ERP's reply |

## 5. Steps

| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Plan the writes | Code | Resource items first, then templates, then Tender lines; skip anything that already exists (the ERP methods report `reused`) |
| 2 | Check | Code | Template rules checks repeated; every breakdown line is sent with rate 0 and no `expected_total`: **T4 never prices; pricing is only the pricing agent's job (T5), on the Tender (M-29)**; every item exists or is in the create list; materials with no Item are flagged and excluded |
| 3 | Propose | Code | Each write becomes a proposal in a single package (FR-APR-06) |
| 4 | Execute on approval | Code | The platform's executor runs them in order as the approving user; a failure stops the rest and reports which ran |

No model is used by this agent.

## 6. Tools

| Tool | Kind | System + endpoint | Approval |
| --- | --- | --- | --- |
| ~~`propose_create_resource_item`~~ | Not used (M-38) | An item with no ERP match blocks the push until the engineer enters an existing item code; the pusher creates no Items | n/a |
| `propose_create_template_draft` | Write proposal | `create_work_item_template_draft` | Approved with the package |
| `propose_create_template` | Write proposal | `create_work_item_template` | Approved with the package |
| `propose_add_boq_lines` | Write proposal | `add_boq_lines` | Approved with the package |
| `list_templates`, `list_items`, `get_tender` | Read | contracting v1 | None |

## 7. Human approval points

**Push needs a confirmation (M-36).** Clicking Push (one template) or Push approved (all approved ones) opens a confirmation that lists exactly what will be created: each template with its breakdown, and any new resource Items it needs. Confirming that list is the human approval; each write is still recorded as its own proposal and audit entry. Adding the lines to the Tender is a separate action, "Add all to Tender", on the BOQ review screen (below and in the T6 spec).

The package preview lists, in order, the items, templates and Tender lines to be created, each with its source. The engineer can untick any write. Approving the package does not make all writes at once without record: each is its own proposal with its own result and audit event. On reject nothing is written. Nothing is submitted or completed.

## 8. Model selection

None. Cost per run is zero.

## 9. Data sensitivity

Template content and prices. The only outward call is to the ERP.

## 10. Prompts

Not applicable.

## 11. Failure modes

| Failure | Detection | Behaviour |
| --- | --- | --- |
| Template name already exists with different content | ERP `DuplicateEntryError` | Stop for that template, report; the engineer renames (rules §3) |
| Breakdown total mismatch | ERP rejects, or pre-check | Nothing for that template is kept; the line is shown with the difference |
| Partial failure in the package | Executor result | Earlier writes stay; the report lists done and not done; running again skips what exists |
| Tender is Complete | ERP message | "Create a revised version to change it"; offers nothing automatically |

## 12. Evaluation

Test by replay on the ERP test site: create from approved fixtures, run twice (idempotent), compare with expected documents. Metrics: created equals approved, zero extra writes, correct reuse on rerun. Threshold: 100%.

## 13. Monitoring

Audit events per proposal; the Quality tab's rejected and failed counts.

## 14. Acceptance criteria

- [ ] Writes only approved proposals; a test proves zero ERP writes before approval.
- [ ] Idempotent: a second run reuses and adds nothing.
- [ ] Never creates a material (stock) Item; flags it.
- [ ] Never submits, cancels or deletes anything.
- [ ] A failure in the middle reports exactly what was and was not created.

## 15. Open questions

Q17 answered (M-32): AI-created templates are not marked in the ERP; the engineer's review before approval is the only check. Prices are not a T4 concern: templates stay at rate 0 and T5 prices the Tender's own rows (M-29).
