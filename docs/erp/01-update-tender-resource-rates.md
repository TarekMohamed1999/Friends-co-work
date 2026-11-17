# ERP method spec: `update_tender_resource_rates`

Nov 17, 2026 · Tarek Mohamed · Status: draft for the ERP developer · Needed by: the Tender pricing agent (T5), [agent spec](../agents/tender-pricing.md), decision M-29 · App: `contracting`, external API v1

## 1. Why

Prices belong to each Tender, not to templates (M-29). A Tender line created from a template copies the template's resource rows (materials, labour, subcontract, equipment) with their rates, which are 0 for AI-created templates. Today the engineers type each rate on the Tender in the ERP desk. The pricing agent finds the rates from purchase history and proposes them; after the engineer approves, the platform must write them to the Tender's own resource rows. **The v1 API has no method that does this.** (It can add lines, change quantities and create templates, but not change a resource rate on a Tender.)

## 2. What exists today (read on 17 Nov 2026)

| Area | Finding |
| --- | --- |
| Precedent | `update_subcontractor_contract_lines(..., resources=[{table, row_name, rate}])` in `_contract.py` (`_resource_rate_changes`) sets rates on a contract's own resource rows, rejects any other field, and lets the controller roll the prices up. |
| Tender resource tables | `material_items`, `labor_items`, `subcontract_items`, `equipment_items`; each row has `work_item` (BOQ row index), `boq_row_id`, `item`, `qty_per_unit`, `qty`, `currency`, `exchange_rate`, `rate`, `amount`, `rate_egp` and cost layers. |
| Calculation | `Tender.calculate_resource_quantities` recomputes `qty`, `exchange_rate`, the cost layers, `amount` and `rate_egp` on every save. `exchange_rate` is **resolved server-side from the Tender's own Currencies table** and never trusted from the caller; a currency not in that table makes the save fail. |
| Template rows | Rows copied from a template start in the base currency with `exchange_rate` 1. |
| Guards | `load(doctype, name, "write")`, `prepare_save(doc, modified)` (stale `modified` raises `TimestampMismatchError`), a Complete Tender rejects edits (`validate_not_complete_locked`), rate fields are hidden from roles that may not see Tender rates (FR-05). |
| Existing Tender writes | `add_boq_lines`, `update_tender_boq_quantities` (quantities only), `create_revised_version`, `mark_tender_complete`. None sets a rate. |

## 3. Requirements

| ID | Requirement |
| --- | --- |
| R1 | New whitelisted POST method `update_tender_resource_rates(tender, modified, rows)` in `v1.py`, implemented in `_tender.py` next to `update_tender_boq_quantities`. |
| R2 | `rows` is a list (JSON string or list, via `parse`) of `{table, row_name, rate}`. `table` must be one of `material_items`, `labor_items`, `subcontract_items`, `equipment_items`. `row_name` must be a row of that table **on this Tender**. `rate` is a number greater than or equal to 0. Any other key in an entry is rejected ("takes only table, row_name and rate"), as in the contract precedent. |
| R3 | The method loads the Tender with write permission, calls `prepare_save(doc, modified)`, and rejects a Tender whose status is Complete with the standard "create a revised version" message. A stale `modified` raises `TimestampMismatchError`. |
| R4 | The caller must be allowed to see and change Tender rates: a user whose role hides Tender rates (FR-05) is refused with a permission error and nothing changes. |
| R5 | **Everything is checked before anything is applied.** A bad entry (unknown table, row not on the Tender, negative or non-numeric rate, extra key) leaves the Tender untouched. |
| R6 | Only `rate` is set. The row's `currency` stays as it is (base currency for template rows). The caller converts any foreign price to the base currency before sending, so the Tender's Currencies table is not involved. (Alternative rejected: accept `currency`; it needs the currency in the Tender's table and an exchange rate the Tender resolves itself.) |
| R7 | One `doc.save()` for the whole batch, so the controller recalculates `amount`, `rate_egp`, cost layers and totals. The batch lands whole or not at all. At most 2,000 rows per call; more raises an error naming the limit. |
| R8 | Setting a row to the rate it already has is a no-op for that row (no error). If every entry is a no-op the method returns the current view without saving. |
| R9 | The method returns the same envelope as the other Tender writes (`_view(doc)`): `{data, meta}` with the new `modified`, plus `changed` (the count of rows actually changed). |
| R10 | The method sets no sell rate, client rate, quantity, item or template reference, and creates or removes no rows. Template rates are out of scope (M-29). |
| R11 | Documented in the v1 module docstring and its method list; no breaking change to existing methods. |

## 4. Out of scope

Setting rates on templates; foreign-currency entry (R6); sell rate and client rate; creating or removing resource rows; changing quantities (`update_tender_boq_quantities` does that); recording the price source on the row (see question 1).

## 5. Test cases (in `test_v1_tender.py` style)

| # | Case | Expected |
| --- | --- | --- |
| T1 | Set a rate on a material row | `rate` updated; `amount`, `rate_egp` and totals recalculated; `modified` changes |
| T2 | Set rates on rows in all four tables in one call | All updated in one save |
| T3 | Stale `modified` | `TimestampMismatchError`, nothing changed |
| T4 | Tender is Complete | Rejected with the revised-version message |
| T5 | `row_name` of another Tender or of the wrong table | Rejected, nothing changed |
| T6 | One valid and one invalid entry | Rejected as a whole; the valid one is not applied |
| T7 | Negative or non-numeric rate; rate 0 | Negative and non-numeric rejected; 0 accepted |
| T8 | Extra key (`qty`, `currency`, `item`) in an entry | Rejected |
| T9 | User with no write permission, and user whose role hides rates | Permission error, nothing changed |
| T10 | Same rate as today | No-op, no new `modified`, `changed` = 0 |
| T11 | More than 2,000 rows | Error naming the limit |
| T12 | `rows` as JSON string and as a list | Both accepted |

## 6. How the Co-worker platform uses it

The pricing agent builds one proposal per Tender with the rows to change and the evidence behind each rate (document, supplier, date, source type). The platform's executor, after the engineer approves, calls `contracting.contracting.api.external.v1.update_tender_resource_rates` as the signed-in user. The method name passes the platform's deny pattern (it contains none of submit, cancel, delete, amend, rename, bulk, set_value) and is added to T5's write allowlist. The proposal's `base_modified` is the Tender's `modified` the agent read, so a Tender edited meanwhile is refused (the drift check).

## 7. Rollout

Implemented and reviewed in the contracting app by the ERP developer; tests above run in the app's own suite; deployed to `site1.local` first, then production. No schema change. The platform's staging check (doc 05, S12/S13) adds a call of this method by a Tender-role user on a test Tender.

## 8. Open questions for Tarek and the developer

1. **Record the source on the row?** The Tender rows have no field for the price's source (supplier, document, date). The platform keeps the evidence in its own audit. Do you want the method to also add a Comment on the Tender listing what was changed and where each price came from, so the ERP history shows it?
2. **Which roles?** Should every role that can edit a Tender's rates be allowed (default), or only Tender Engineer and Tender Manager roles?
3. **Zero rates.** Allow setting a rate back to 0 (R2 says yes), or should 0 be refused as "probably a mistake"?
