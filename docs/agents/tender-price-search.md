# Agent Spec: Tender — Internet price search

Version 1 · Nov 18, 2026 · M-72 · BRD FR-PRC-02, FR-PRC-06 · Code `backend/app/agents/departments/tender/price_search.py` (slug `tender.price_search`, prompt `t5w-1`)

## 1. Purpose
For one item that has no usable price (or whose price the engineer doubts), find market prices on the internet and show them as **references**. It is never automatic and never writes anything.

## 2. Users and trigger
A tender engineer with the agent granted. The **Search the internet** button in a price cell starts a run for that item; the agent also has its own page (item, unit). The admin turns the option off by switching the agent off.

## 3. Inputs
`item` (the generic item name, required) and `uom` (optional). Nothing else leaves the platform: no project, Tender, supplier, quantity or company data.

## 4. Outputs
Up to 5 candidates: price, currency, unit, page address, page title, date, note; plus a one-line answer and the note "check the page before you use one". The engineer may **Use this price**: it becomes a typed rate with the flag "from the internet" (the basis switch removes it). No ERP write.

## 5. Steps
| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Clean the input | Code | One line, 200 characters; an empty name is refused |
| 2 | Search and read | Model with the provider's web-search plugin, through the gateway | Zero retention is still forced; instructions say: report only prices on the pages found, never estimate, prefer Egypt and EGP, newest first |
| 3 | Check the shape | Code | Keep only a positive price with an http(s) link; at most 5 |
| 4 | Audit | Code | Event `web_search` with the number of candidates only |

## 6. Tools
None. No ERP method.

## 7. Human approval
The engineer chooses a candidate; nothing becomes a price without that click.

## 8. Model selection
Any model on a zero-retention connection that works with the provider's web plugin; starts on the pricing agent's model (deepseek flash). Cost: one small model call plus the provider's search fee per item.

## 9. Data sensitivity
Item names are generic. The pages are public. No price from the ERP is sent.

## 10. Failure modes
No result: "No price was found." A candidate with no link or price is dropped. The model may mis-read a page (price for another grade or country): hence the note and the link; the code cannot verify the page. Budget caps apply as for any run.

## 11. Evaluation
Not measured yet: share of searches with a usable price for Egyptian items, and cost per search. Measure on the golden BOQs' no-price items.

## 12. Acceptance
Only item name and unit are sent; the web plugin and zero retention are in the request; bad candidates are dropped; no ERP write; audit has counts only; the button is absent on read-only results (tests `test_price_search.py`, `web-search.test.tsx`).
