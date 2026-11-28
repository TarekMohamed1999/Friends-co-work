# Agent Spec: Tender — T2 BOQ breakdown engineer

Nov 18, 2026 · Tarek Mohamed · Status: approved (M-54), prompt `t2-8` (M-73, M-74) · Slug `tender.breakdown_engineer` · Part of [04 Problem Definition, Sprint 2](../04-problem-definition-sprint-2.md)

## 1. Purpose

For each BOQ line, find the Work Item Template V2 that already describes the work and reuse its breakdown; when none exists, propose a breakdown in the ERP's four parts (materials, labour, subcontract, equipment) with quantities per unit. Replaces the engineer searching the template library and building breakdowns by hand.

## 2. Users and trigger

| Who runs it | When | From where | Required grants |
| --- | --- | --- | --- |
| Tender engineer | After T1 produced lines | Agent card, or as a child run of T6 | Run on `tender.breakdown_engineer` |

## 3. Inputs

| Input | Format | Limits | Required | Notes |
| --- | --- | --- | --- | --- |
| BOQ lines | Output of T1 (by reference to a run) or a pasted/uploaded list | Up to 500 lines per run, processed in batches | Yes | Sub-items carry `parent_text`; matching uses it with the line's own text. Lines already matched can be skipped |
| Tender | ERP Tender name | One | No | For context (category, project type) |

## 4. Outputs

| Output | Type | Fields | Evidence required |
| --- | --- | --- | --- |
| Match per line | List | `item_no`, `template` (ERP name or none), `confidence`, `reason`, `alternatives` (up to 3), `unit_agrees` | The template's own title, unit and description shown beside the BOQ text |
| Proposed template (lines with no template) | List | `title`, `unit`, `category`, `description` **from T3** (T2 calls T3 as a helper, M-34), plus the breakdown below |  |
| Proposed breakdown (lines with no template) | List | Per part: `item` (an existing ERP Item code, or **"no item found"** which blocks the push, M-38), `qty_per_unit`, `unit`, `source` (`template X`, `similar templates`, `model knowledge – check`) | Source template and row, or the label "model knowledge – check" |
| Material gaps | List | Material the ERP has no Item for | Flagged for the stock department; never created |

## 5. Steps

| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Load the template library | Code | `list_work_item_templates` (name, description, unit, category), cached for the run |
| 2 | Shortlist candidates per line | Code | Port of contracting-hub `match_templates`: normalised Arabic text, number and unit agreement, token overlap; top 8 per line |
| 3 | Choose the match | Model | Given the line and its shortlist, choose one or "none" with a reason; a vote of more than one reading may be used if the golden set shows it helps (hub `vote.py`) |
| 4 | Check | Code | Unit must agree (or be convertible); every number in the template name must appear in the BOQ text or the line is flagged; a "none" with a very close template raises a question |
| 5 | Ask when more than one template fits | Human | The agent **asks, it does not pick** (M-27): when two or more candidates are plausible, a question shows the BOQ line and each candidate (title, unit, description) with "neither" (FR-AGT-11). The margin that counts as "plausible" is set from the golden set. One question per line, batched on one screen |
| 5b | Titles, then the **breakdown style per item (M-66, M-67)** | Code, model, human | For lines with no template the titles and duplicate check (T3) come first. Then **item by item**: the engineer chooses **self implementation** or **subcontract** for that item (answers "for all remaining" cover the rest; a `style` input applies to every item), the agent reads the closest existing templates built the same way, a close one lends its breakdown, the model completes it following their balance (the style leans the breakdown, it does not fix it: subcontract is not necessarily one subcontract item), items are mapped to ERP Items, and the finished proposal is shown on the page at once (**live progress**, step "Item k of n") |
| 6a | Company references (M-70) | Code, model | For each item the **librarian** (see [tender-librarian.md](tender-librarian.md)) finds relevant passages in the department's Inventory (previous projects' breakdowns, rate analyses, specifications, approved precedents) and the suggestion prompt gets them as "Company references"; the item shows "Based on: titles" |
| 6b | Consistency check (internal reviewer, M-69) | Code, model | After all items are built, similar proposed items are grouped and an internal reviewer makes their breakdowns near-similar, lists every change with its reason, and keeps the original for Undo. See [tender-breakdown-consistency.md](tender-breakdown-consistency.md) |
| 6 | Build a breakdown for "none" | Model | **Works like a senior Egyptian tender engineer (M-73, prompt `t2-7`)**: the answer starts with an `analysis` (trade, main element, every specification number, the BOQ unit, which the model is now given, the scope such as labour only or supply only, and the method of execution in 3 to 7 steps); the resources are derived from the method steps; every line carries its own `unit` and a one-line `basis` (norm, arithmetic, waste, "assumed:" when the BOQ does not fix it), shown to the engineer under the line. The call runs at **temperature 0**. **Considers the tools and equipment the work needs, as well as the materials** (and labour and subcontract), so the equipment part is not left empty (M-37). **Small hand tools and consumables are recorded under materials**, as the engineers do today (M-40); machines and plant go in the equipment part. From the closest existing templates' breakdowns first; model knowledge **is allowed to suggest** what is missing (M-27), always labelled "model knowledge – check", shown as a suggestion the engineer accepts or edits, never applied silently. An accepted suggestion goes to T4 as a breakdown with **rate 0**: templates are not priced, prices are set on the Tender (M-29) |
| 7 | Map breakdown items to ERP Items | Code, then model, then human | Exact and fuzzy match against `list_item_options` (hub `item_map`), then **item retrieval (M-63, `item_rag.py`)** for names no code or identical name settled: the model writes short search words (Arabic, English, synonyms), the code searches the ERP as the user and ranks the hits, the model judges which real item is the same resource, with the unit the suggestion was given in as a hint between near-identical candidates (never a reason on its own to reject the right resource, M-74) (one refinement round at most), the code checks the choice is a real hit that fits the part; the best item is shown as a **suggestion the engineer accepts**, with the next nearest as options; **an item with no match, or no similar item, in the ERP is flagged "no item found" and the template cannot be pushed until the engineer enters an existing ERP item code for it by hand** (M-38). The agent never creates an Item |
| 8 | Get the title and hand over | Code, calling T3 | For each "none" line T2 **calls T3 for the template title** (M-34), so the proposed template is the title plus its breakdown together. Matches go to T5. The results screen then shows each proposed template with **Push** (that template) and **Push approved** (all approved ones), which create the templates in the ERP (M-33, M-34) |

### To-do list shape (FR-AGT-10, M-60)

The agent is code-driven, so the platform writes its to-do list: the agent declares these items (`plan_steps`, English and Arabic), the engine shows the list before work starts, the agent moves it forward with `ctx.plan_to(i)`, and the engine marks every item done when the output is ready. A run waiting for an answer keeps its list.

1. Read the BOQ lines and the ERP templates
2. Match each line to a template (ask when two fit)
3. Let the model choose among close matches
4. Build breakdowns for lines with no template
5. Write titles and check duplicates
6. Prepare the result

## 6. Tools

| Tool | Kind | System + endpoint | Approval |
| --- | --- | --- | --- |
| `list_templates`, `get_template` | Read | `list_work_item_templates`; Work Item Template V2 and its four tables | None |
| `list_items` | Read | `list_item_options` | None |
| `ask_user`, `update_plan` | Read | Platform | The user's answer |

It has no write tools. Creation of templates and items is T4's job after approval.

## 7. Human approval points

**The engineer can add lines to a proposed template's breakdown** (M-35): in any of the four parts (materials, labour, subcontract, equipment) they add a line by picking an ERP Item and entering the quantity per unit, and they can edit or remove any suggested line. An added line is labelled "added by the engineer"; its rate is 0. An Item must exist in the ERP: a line whose item has no match or no similar item is flagged and the **Push buttons stay disabled for that template until the engineer enters the item code manually** (M-38); nothing is created for it. The engineer enters the code **on the agent screen itself** (the results screen, in the flagged line), not in the ERP; the field checks that the code is an existing ERP Item (M-39). Each change is saved as a new version of the result (D19), so nothing is lost.

One review table: each BOQ line beside its matched template (title, unit, description, confidence, reason) or its proposed breakdown with a source label on every line. The engineer can change a match from the alternatives, edit quantities, and mark a line "no template needed". T2 itself writes nothing; the **Push** and **Push approved** buttons on this screen run the pusher (M-33, M-34) and create templates only after the engineer confirms.

## 8. Model selection

| Step | Model | Capabilities needed | Privacy | Est. tokens in/out | Est. USD per run |
| --- | --- | --- | --- | --- | --- |
| 3 Choose the match | From the golden set (Q21) | Arabic, structured output | ZDR, no training | The hub's run: about 35k tokens for 83 lines | Unmeasured; the hub's figure is on a free model |
| 6 Breakdown | From the golden set; stronger model; **temperature 0** (M-73) | Arabic, construction knowledge, structured output; the analysis and basis fields add output tokens | ZDR, no training | About 2k in / 1k out per unmatched line (assumption) | Unmeasured |

Starting model (M-48, to confirm on the golden set): **DeepSeek**. **Not `deepseek-v4-pro` for now; cheaper models only (M-49).** Variants to compare: `deepseek-v4.1-flash-1017`, `deepseek-v4.1-flash`, and the cheaper text-only `deepseek-v4-flash-0731` (T2 reads text, no vision needed). Kimi K3 was checked and is **not** cheaper for this work: its output costs $16 per million tokens against $0.50 for `deepseek-v4.1-flash-1017`, and a breakdown suggestion is output-heavy.

## 9. Data sensitivity

BOQ text and template names (company know-how). Sent only through the zero-retention gateway; the library itself stays in the ERP.

## 10. Prompts

Platform preamble, then: the ERP's templates are the source of truth; choose only from the shortlist given; never invent a template name; say "none" when unsure; label every breakdown line with its source; for each work item think through all four parts, **including the tools and equipment used (for example a concrete pump, vibrator, scaffolding, excavator, compressor), not only the materials** (M-37). Put machines and plant in the equipment part, and small hand tools and consumables in the materials part (M-40). The item names are written in the language of the BOQ line (Arabic BOQ, Arabic names). The suggestion prompt (`SUGGEST_RULES`, prompt version `t2-7`, M-73; now `t2-8`, M-74, see below) is written as a senior Egyptian tender engineer's method in four steps: understand the item (the `analysis` field, filled before any line), derive the resources from the method, quantify with unit and basis (norms from the row's Company references first, then the examples, then Egyptian practice: ECP 203, ECP 204, the general specifications for building works), and check itself (main element present, nothing duplicated or subcontracted twice, machines in equipment, scope respected). `t2-6` added company references. **`t2-8` (M-74):** the item-retrieval judge (`JUDGE_RULES`) also sees the unit the suggestion was given in, as a hint between near-identical candidates; the consistency reviewer (`CONSISTENCY_RULES`) sees each line's unit and basis, compares quantities in the same unit, leaves differences the basis explains, and gives a new basis with a changed quantity. The prompt text lives in `backend/app/agents/departments/tender/breakdown.py` (`HEAD`, `SUGGEST_RULES`, `STYLE_RULES`, `CHOOSE_RULES`, `QUERY_RULES`, `JUDGE_RULES`, `CONSISTENCY_RULES`). The title rules file (`template_rules.md`) belongs to T3 only; T2 does not read it.

## 11. Failure modes

| Failure | Detection | Behaviour |
| --- | --- | --- |
| Model names a template not in the shortlist | Code check | Treated as "none", flagged |
| Unit disagreement | Unit check | Match kept as a candidate with a warning, not auto-chosen |
| Library empty or unreachable | ERP error | "I could not read the template library from the ERP", run fails visibly |
| Too many lines for one run | Count | Processed in batches with a progress step each; budget block stops safely |

## 12. Evaluation

Golden set: BOQ lines with the engineer-approved template (or "none"), starting with the hub's 83-line sample and its saved results. Metrics: match accuracy, false match rate (a wrong template chosen is worse than "none"), approval-without-edit rate. For proposed breakdowns (planned, M-73 step 2): main element present, quantity within 10 to 15% of the engineer's figure, scope respected, and the same item giving the same breakdown on two runs. Threshold: at least 95% match accuracy and a false match rate under 2%.

## 13. Monitoring

Quality tab: edit rate per agent; a spike in "none" or in edited matches after a model or prompt change.

## 14. Acceptance criteria

- [ ] At least 95% accuracy on the golden set; false match rate under 2%.
- [ ] Never proposes a template that is not in the ERP.
- [ ] Every breakdown line has a source label; model-knowledge lines are visibly marked.
- [ ] Every model-suggested line shows its unit and the basis of its quantity; the model is given the BOQ unit and runs at temperature 0 (M-73).
- [ ] The engineer can add, edit and remove breakdown lines of a proposed template before pushing; the pushed template matches what the engineer saved.
- [ ] When more than one template is plausible, it asks and uses the answer; it never picks silently.
- [ ] No ERP write by this agent (test with a zero-POST assertion).

## 15. Open questions

Q21 model; Q24 reuse of the hub's matcher; **M-73 step 2 (not built):** a norms table per trade owned by the engineers (consumption, waste, productivity, confirmed against Egyptian practice), a trade classifier that loads it, a code validator of quantities with one retry, and breakdown scoring on the golden set; whether a vote of several readings is worth its cost (decide from the golden set).

### Items per part (M-61)

The ERP accepts, per part of a breakdown: materials = stock items; labour = Item Group `Labor`; subcontract = `Subcontractors Items`; equipment = `Equipment`. The agent maps each item name only among Items that fit its part (no fitting match means flagged, M-38), the engineer's picker offers only those, and Push checks them before the ERP is called.

### Learning events (M-77, M-85; Part A)
What the engineer does with T2's output is recorded as learning events (edit diffs, approvals, rejections, the ERP item chosen for a suggested name, the style answer, the approved push) for later reuse and mining. Recording is write-only, changes nothing T2 does, and holds no prices. Design: doc 05 C35.
