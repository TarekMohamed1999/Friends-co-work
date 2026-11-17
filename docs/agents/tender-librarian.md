# Agent Spec: Tender: Librarian (internal)

Nov 17, 2026 · Tarek Mohamed · Status: built (M-70) · Internal agent: no card, no grant; runs inside the working agent's run (its model and embedding calls and cost belong to that run) · Code `agents/departments/tender/librarian.py`

## 1. Purpose
When an agent runs, find the relevant passages in the department's **Inventory** (the engineer's own price lists, previous projects' breakdowns, rate analyses, specifications, approved precedents) and give the working agent a compact **context pack**, with its sources named. Reference context only: never memory, never a lesson.

## 2. Steps
| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Is there anything to find? | Code | No ready, enabled document of the wanted types in this department: no model call, empty pack |
| 2 | Write queries | Model (batched) | Up to 3 short search sentences per task, in Arabic and English |
| 3 | Search | Code | Embed the queries (gateway), cosine search in `inventory_chunks` (department, enabled, status ready, wanted types), merge, drop passages below similarity 0.2, keep 6 per task |
| 4 | Judge | Model | Chooses passages **by number** (at most 3 per task) that are truly useful; a number that was not offered is ignored |
| 5 | Pack | Code | The original text of the chosen passages, 500 characters each, 1200 per pack, labelled with title, type and date; sources = document titles. The model never writes the pack |
| 6 | Audit | Code | `inventory_retrieval` with counts only |

Used by: **T2** (types: project breakdown, rate analysis, specification, approved breakdown, other: "Company references" in the suggestion prompt; the item card says "Based on: titles") and **T5** (price lists and quotations: `price_rows`, one embedding batch and one judge call per batch of items; the chosen rows become price documents kept private, with the M-43 and M-57 rules).

## 3. Safety
Reads only the Inventory; writes nothing. Passages are wrapped as untrusted documents. The pack is data, not instruction. Results are kept in the run memo (a replay costs nothing). Retrieval sits behind `inventory.search_chunks` / `search_prices`, so the store can change.

## 4. Acceptance
- An empty Inventory costs no model call.
- A pick outside the found passages is ignored; the pack text is the document's own text.
- Disabled, not-ready and other departments' documents are never found.
- The user never sees a price list's supplier, title or prices through the pricing result (leak test).
