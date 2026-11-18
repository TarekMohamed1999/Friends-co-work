# Agent Spec: Tender — T2b Breakdown consistency reviewer (internal)

Nov 17, 2026 · Tarek Mohamed · Status: built (M-69); unit and basis aware (M-74, prompt `t2-8`) · Internal agent of T2: no card, no grant, runs inside the T2 run (its model calls and cost belong to that run) · Code `agents/departments/tender/consistency.py`

## 1. Purpose
Similar BOQ items (same work, another grade or size) must get near-similar breakdowns. The reviewer checks T2's proposed breakdowns across such items and fixes the differences that the BOQ texts do not explain.

## 2. Steps
| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Group | Code | Proposed items of the run with the same style and a compatible unit, BOQ text similarity at least 0.55; groups of 2 to 8, at most 25 groups. Items matched to an existing ERP template are not touched |
| 2 | Review | Model (one call per group, kept in the run memo) | Given each item's text, unit, style and numbered breakdown lines (each with its own unit and basis when T2 gave them, M-74), find what differs without a reason in the texts (a resource the siblings have, the same resource named or chosen differently, quantities that do not scale with the specification) and answer with fixes by reference: add_from, set_qty, replace_with, remove, each with a reason in the BOQ language. Quantities are compared in the same unit (converted first); a difference the basis explains from the BOQ text is left alone; a changed quantity comes with its new `basis` |
| 3 | Verify and apply | Code | A fix must refer to lines that exist; a sibling's line is copied as it is (no item is invented, no duplicate added); a quantity must be above 0 and within 0.2x to 5x of the old one; at most 6 changes per item; the last line is never removed; the style is never changed. A new basis given with an accepted quantity change replaces the line's basis (the original stays in `breakdown_before`). Refused fixes are listed as notes |
| 4 | Record | Code | The item keeps `breakdown_before` (original) and `consistency` {group, changes with reasons, note, refused}; the hard checks run again (`recheck`); audit event `consistency_check` with counts only |
| 5 | Human | Engineer | Sees the change list on the item and can **Undo** it; everything else stays as for any proposal (approval before Push) |

## 3. Safety
No ERP read or write. No prices. A group already reviewed is not asked again after a question (memo). BOQs with no similar items cost nothing.

## 4. Acceptance
- Similar items in a run get near-similar breakdowns; the changes are visible with their reasons and can be undone.
- Different styles, units and unrelated items are never compared.
- A fix that refers to a missing line or an out-of-bounds quantity is refused (test).
- The review prompt shows each line's unit and basis; a quantity change carries its new basis onto the line (test, M-74).
