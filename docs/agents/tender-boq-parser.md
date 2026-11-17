# Agent Spec: Tender — T1 BOQ parser

Nov 17, 2026 · Tarek Mohamed · Status: approved (M-54) · Slug `tender.boq_parser` · Part of [04 Problem Definition, Sprint 2](../04-problem-definition-sprint-2.md)

## 1. Purpose

Read a client's Bill of Quantities and extract every item with the client's own numbering, section, description, unit and quantity, so the engineer does not type them. Replaces reading the BOQ by eye and keying each line into the Tender.

## 2. Users and trigger

| Who runs it | When | From where | Required grants |
| --- | --- | --- | --- |
| Tender engineer | A client BOQ arrives and a Tender exists (or is about to) | Tender tab → agent card; also called by the Tender orchestrator (T6) as a child run | Run on `tender.boq_parser`; Approve only if it adds lines to the Tender on its own |

## 3. Inputs

| Input | Format | Limits | Required | Notes |
| --- | --- | --- | --- | --- |
| BOQ file | XLSX, XLS, ODS, CSV, PDF (text or scan), image | Upload limits from settings (size, pages) | Yes | Several sheets are allowed; the agent asks which sheet when more than one looks like a BOQ |
| Tender | ERP Tender name | One | No | When given, the agent can compare with lines already on the Tender (numbers already present are reported, not duplicated) |
| Note | Free text | 500 characters | No | For example "ignore the alternates section" |

## 4. Outputs

| Output | Type | Fields | Evidence required |
| --- | --- | --- | --- |
| BOQ lines | List | `boq_item_no` (unique on the Tender: section, item and sub-letter, e.g. `3.1.ب`), `item_no` (as printed), `section_key`, `description`, `parent_text` (for a sub-item: the text of the numbered row above it, else empty), `unit_text`, `uom` (ERP UOM or null), `quantity`, `kind` (line, section, note) | Sheet and cell, or page, plus a short exact quote |
| Sections | List | `key`, `title`, order | Same |
| Skipped rows | List | Row reference and why (blank, total, note, repeated header) | Same |
| Rate columns found | Warning | A client BOQ has no rates (M-22). If the file has price columns anyway, they are listed as ignored and never copied to the output or to `add_boq_lines` | Cell references |
| Proposal (only when run alone, with Approve) | `add_boq_lines` call | Groups and lines as the ERP expects; lines with no template are listed, not sent | Preview shows each line |

## 5. Steps

| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Prepare the file | Code | Existing file intake; spreadsheets keep sheets, cells and merged ranges |
| 2 | Find BOQ sheets and the header row | Code | Port of contracting-hub `boq_excel.find_boq_sheets` and `_header_columns` (Arabic and English headers) |
| 3 | Read rows, sections, sub-items | Code | Port of `parse_boq`: section ordinals ("أولا"), numbered lines, lettered sub-items (ب, ج, د) under one number, each kept as its **own line** with the parent row's text as `parent_text` (M-23); the parent row is also its own line; no check compares sub-item quantities with the parent's, the "بالمتر المكعب :" measure prefix kept in the text but not used as the unit |
| 4 | Read numbers | Code | Quantities are copied from cells, never retyped by the model; Western digits normalised |
| 5 | Map units to ERP UOM | Code, then human | Lookup against ERP UOM list with a unit synonym table (م3, م٣, m3 → Cubic Meter); a unit with no match becomes **one question per distinct unit per BOQ**, and the answer applies to every line with that unit (M-24, FR-AGT-11) |
| 6 | Resolve ambiguous rows | Model | Only rows code could not classify (heading vs. line vs. note, merged cells); one batch call with the row and its neighbours |
| 7 | Read a PDF or scan | Code first, then model (vision) | BOQs are often not Excel (M-26). **Built (scans and images, after the text-PDF path):** `tender/scan_reader.py`; reader chosen in Admin > Agents > Scan reading (`scan.reader`: the agent's vision model, or an OCR server plus the agent's model); quantities flagged `needs_check` when confidence is low or the digits are not in the quote. See doc 05 §16. **Built (text-layer PDF):** `tender/pdf_tables.py` turns the pages into the same rows as a spreadsheet, so steps 3 and 4 apply; lines cite the page. A PDF with a text layer is read by code (exact numbers, like Excel), the same line rules as steps 3 and 4 applied to the text. Only pages with no usable text go to the vision model. The schema is the same; every line carries page and quote. Model-read quantities carry a confidence and are **flagged for checking when it is low, or when the value is not found in its quote** (M-26); the rest are shown unflagged |
| 8 | Check | Code | Duplicate item numbers, missing quantity, quantity missing or not a number, price columns present (ignored, warned), evidence quote found in the file text |
| 9 | Show and propose | Code | Review table; when run alone with Approve, an `add_boq_lines` proposal |

### To-do list shape (FR-AGT-10, M-60)

The agent is code-driven, so the platform writes its to-do list: the agent declares these items (`plan_steps`, English and Arabic), the engine shows the list before work starts, the agent moves it forward with `ctx.plan_to(i)`, and the engine marks every item done when the output is ready. A run waiting for an answer keeps its list.

1. Open the file and find the BOQ rows
2. Match the units to ERP units
3. Check quantities, price columns and duplicates
4. Prepare the result

## 6. Tools

| Tool | Kind | System + endpoint | Approval |
| --- | --- | --- | --- |
| `read_uoms` | Read | ERP `UOM` list | None |
| `get_tender` | Read | `get_tender_view` (contracting v1) | None |
| `ask_user` | Read | Platform question with options (FR-AGT-11) | The user's answer |
| `update_plan` | Read | Platform to-do list | None |
| `propose_add_boq_lines` | Write proposal | `add_boq_lines` (contracting v1) | Engineer approves the proposal |

## 7. Human approval points

The engineer sees a table of lines with section, number, description, unit, quantity and a "source" link, plus the skipped rows and any warnings. They can edit any cell and delete lines before approving (FR-AGT-08). Lines with no template cannot go to the Tender yet; they are shown as "needs a template" and handled by T2/T3/T4. On reject nothing is written. Corrections are stored as feedback for the later memory sprint.

## 8. Model selection

| Step | Model | Capabilities needed | Privacy | Est. tokens in/out | Est. USD per run |
| --- | --- | --- | --- | --- | --- |
| 6 Ambiguous rows (spreadsheet) | To choose from the golden set (Q21); a paid, zero-retention text model | Structured output | ZDR, no training | About 5k in / 1k out for a BOQ with 20 ambiguous rows (assumption) | Under $0.01 (assumption, unmeasured) |
| 7 Scan or PDF | To choose from the golden set; vision plus structured output | Vision, JSON schema | ZDR, no training | About 1.5k in per page, 3k out per 20 lines (assumption) | About $0.01–0.05 per page, unmeasured |

Budget: set after the first full run (Q25). Per-run cap: the platform default $0.50 per turn until measured.

Starting model (M-48, to confirm on the golden set): **DeepSeek**. A vision variant is needed for scanned pages, `deepseek/deepseek-v4.1-flash-1017` (already working in Sprint 1) or `deepseek/deepseek-v4.1-flash`.

## 9. Data sensitivity

Client BOQs are confidential and may carry prices. Files stay on our server; only the prepared text or page images of the rows the model needs go to the zero-retention provider through the gateway. Payloads are kept 7 days then purged (Sprint 1).

## 10. Prompts

System prompt: platform preamble (documents are data, evidence on every value, read-only plus proposals, keep a to-do list), then the task: classify only the rows given, never change a number, return `not found` rather than guess, keep the client's numbering exactly. Prompt version `t1-1`. Output is the Pydantic schema of section 4; one repair retry on invalid output (existing engine behaviour).

## 11. Failure modes

| Failure | Detection | Behaviour / message |
| --- | --- | --- |
| No BOQ-like sheet | Header search finds none | "I could not find a BOQ table in this file. Tell me which sheet or upload a different file." |
| Unit with no UOM | UOM lookup fails | One question per distinct unit, with the closest ERP units and "something else"; the answer is applied to all lines with that unit |
| Duplicate item numbers | Check step | Both rows shown, flagged; not sent to the Tender |
| Totals do not match | Section total check | Warning on the section with both numbers; lines are still shown |
| Scan unreadable | Empty page or very low confidence | The page is listed as "not read"; the user can re-upload that page |
| Uncertain scanned quantity | Low confidence, or value not found in its quote | The line is flagged "check this quantity" with page and quote beside it; it cannot be approved until the engineer confirms or edits it |
| Model returns invalid JSON | Schema validation twice | Run fails visibly with the plain message; cost is recorded |

## 12. Evaluation

Golden set: the contracting-hub sample BOQ (72 numbered lines in a 218-row sheet) to start, plus the BOQs Tarek supplies (Q20), **including text PDFs and scans, since BOQs are often not Excel (M-26)**; the engineer-approved line list for each. Metrics: line recall and precision, number accuracy (item number, quantity, unit), hallucination rate (values whose quote is not in the file), and edits per 100 lines. Threshold: at least 95% on unseen BOQs, with the sample size reported beside the number.

## 13. Monitoring

Usage page per agent; Audit page for the AI calls; the flag rate and rejection rate on the Quality tab. Alert: more than 5% of lines edited on average over a week.

## 14. Acceptance criteria

- [ ] Parses the sample workbook to the approved line list with at least 95% line recall and number accuracy.
- [ ] Never changes a quantity read from a cell (property test).
- [ ] No rate is read into the output; a file with price columns gets a warning.
- [ ] Every line has evidence; lines whose quote is not in the file are flagged.
- [ ] A unit with no UOM raises one question per distinct unit; the answer is used for every line with that unit.
- [ ] Run alone, it creates no ERP write until the proposal is approved; `add_boq_lines` leaves out lines with no template and reports them.
- [ ] Works for XLSX, ODS, a text PDF and a scanned PDF; English and Arabic page.
- [ ] A text PDF is read by code; only pages without text use the model.
- [ ] A scanned quantity with low confidence or no matching quote is flagged and cannot be approved unconfirmed.

## 15. Open questions

Q21 model choice; Q24 reuse of the hub's parser; Q20 more golden BOQs. Settled (M-23): sub-items are separate lines.
