# Agent Spec: Tender — T5 BOQ pricing agent

Nov 17, 2026 · Tarek Mohamed · Status: approved (M-54), **pricing rules settled (Q19, M-41, M-44, M-45); blocked only on a new ERP method for writing Tender rates (Q18 answered, M-29)** · Slug `tender.pricing` · Part of [04 Problem Definition, Sprint 2](../04-problem-definition-sprint-2.md)

## 1. Purpose

Price each breakdown line from the company's own purchase history and show the supplier, date and source document behind every rate, so the engineer decides with evidence instead of memory.

## 2. Users and trigger

| Who runs it | When | From where | Required grants |
| --- | --- | --- | --- |
| Tender engineer | After the breakdown is settled | Agent card, or child run of T6 | Run on `tender.pricing`; ERP read on Purchase Invoice, Purchase Order, Item, Supplier |

## 3. Inputs

| Input | Format | Limits | Required | Notes |
| --- | --- | --- | --- | --- |
| Breakdown lines | Output of T2 (by reference) | Up to 2,000 lines | Yes | Item, unit, quantity per unit |
| Pricing rules | Settings | Admin-editable | Yes | Which documents count, maximum age, which rate to pick, scope (Q19) |

## 4. Outputs

| Output | Type | Fields | Evidence required |
| --- | --- | --- | --- |
| Rate per line | List | `rate`, `currency`, `supplier`, `date`, `document` (name and link), `basis` (last, lowest, average), `alternatives`, `age_days` | The ERP document and row the rate was read from |
| Similar-item rate | List | Same, labelled "similar item" with the item used and why | Same |
| Flags | List | No history, price older than the limit, currency conversion used, unit conversion used | The documents involved |
| Proposals | Write proposal | Rates written to the **Tender's own resource rows** (material, labour, subcontract, equipment), never to the template (M-29) | Needs a new contracting method |

## 5. Steps

| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Fetch history | Code | **Price sources (M-41), company-wide: prices from all projects count (M-45).** Purchase Invoices, Purchase Orders and Supplier Quotations for the same Item, **within 2 months** (`pricing.max_age_days` = 60), plus **Subcontractor Contracts, whose unit price per work item template is the price for the subcontract part (M-55)**; **the 2-month limit applies to contract rates too (M-44)**. Each price shows its source type |
| 2 | Convert | Code, then human | Currency to company currency at **today's ERP exchange rate, shown to the engineer, who confirms it** (or edits it) before prices are final (M-44); unit by Item UOM conversions; both flagged |
| 3 | Pick the rate | Code | **Default: the average** of the prices within the age limit; the engineer can switch each line to the last or the lowest price (M-44); alternatives kept |
| 3b | Labour, equipment and subcontract items (M-72) | Code | The rate of the same Item on **earlier Tenders' resource rows** (`Tender` with `Tender Labor Item`, `Tender Equipment Item`, `Tender Subcontract Item`; newest first), source "Tender rate", same age limit and currency rule, flag "rate from an earlier Tender"; price lists also count |
| 3c | Live progress | Code | The prices decided so far are shown while the run works (every item up to 100 items, then every 20) |
| 4 | Find similar items | Model, then code | Only for items with no history: the model suggests similar ERP Items from a shortlist; the rate itself is still read by code |
| 5 | Flag | Code | No history, old price, large spread between alternatives |
| 6 | Ask when needed | Human | For example two plausible suppliers with prices far apart (FR-AGT-11) |

### To-do list shape (FR-AGT-10, M-60)

The agent is code-driven, so the platform writes its to-do list: the agent declares these items (`plan_steps`, English and Arabic), the engine shows the list before work starts, the agent moves it forward with `ctx.plan_to(i)`, and the engine marks every item done when the output is ready. A run waiting for an answer keeps its list.

1. Collect the items and templates to price
2. Read recent purchases and contract prices
3. Confirm exchange rates (ask when a foreign currency is needed)
4. Work out the final rate of each item
5. Find similar items for those with no history

## 6. Tools

| Tool | Kind | System + endpoint | Approval |
| --- | --- | --- | --- |
| `get_item_prices` | Read | Purchase Invoice Item, Purchase Order Item, Supplier Quotation Item, by item, with supplier and date | None |
| `search_web_prices` | Read, **optional, engineer-triggered** (FR-PRC-02) | A web search provider, by generic item name and unit only; results shown as "web price – check" with address, date and quote; never chosen automatically | None |
| `get_price_list_rates` | Read | Price lists uploaded to the platform (FR-PRC-03..05); a list **counts even when older than the 2-month limit, with a visible "older than the limit" warning** (M-43) | None |
| `get_contract_rates` | Read | Subcontractor Contract lines (`get_subcontractor_contract_view`, `list_subcontractor_contracts` in contracting v1): the line's `unit_price` per `work_item_template` **is the price for the subcontract part (M-55)** | None |
| `get_exchange_rate` | Read | Currency Exchange | None |
| `list_items`, `ask_user`, `update_plan` | Read | contracting v1; platform | The user's answer |
| `propose_set_rates` | Write proposal | `update_tender_resource_rates` (**a new contracting v1 method; it does not exist yet; specified in [erp/01-update-tender-resource-rates.md](../erp/01-update-tender-resource-rates.md)**; the platform converts to the base currency with the engineer-confirmed rate before sending) | Engineer approves |

## 7. Human approval points

**Price lists (M-43, M-70):** the librarian finds rows of the Inventory's price lists and quotations that are the same item (embedding search, a model judges by number); they become price documents of source "Price list", kept private. A list counts even when older than the limit, flagged "price list is older than the limit"; the user sees only the final rate, the count and flags.

**What the engineer sees (M-57):** per breakdown item only the final rate, its basis (average, last, lowest, typed), how many documents it rests on and flags (no history, no recent price, converted). **Never** a supplier, document name, date, individual price or old reference price. The documents and prices behind a rate are kept on the server, visible to nobody in the platform, and are purged with the other payloads. **Reads (M-58):** all price reads use the dedicated read-only service account, not the user's session; the agent and the platform audit record that the lookup happened, not the prices.

A table of breakdown lines with rate, basis and flags; the engineer picks another basis or types a rate by hand before approving. Until the new ERP method exists the agent shows and exports prices but writes none.

## 8. Model selection

| Step | Model | Capabilities needed | Privacy | Est. tokens in/out | Est. USD per run |
| --- | --- | --- | --- | --- | --- |
| 4 Similar items | From the golden set (Q21) | Arabic, structured output | ZDR, no training | About 1k in / 0.2k out per item without history (assumption) | Unmeasured |

Starting model (M-48, M-50, to confirm on the golden set): **paid `nvidia/nemotron-3.5-lightning`**, with the free variant ruled out and other cheap models (`deepseek-v4-flash-0731`, `nemotron-3-nano-30b-a3b`) compared against it. The free Nemotron variants (`:free`) are **not allowed** because they have no zero-retention endpoint (BR-03); the paid `nvidia/nemotron-3.5-lightning` ($0.07 / $0.20 per million tokens) or `nemotron-3-nano-30b-a3b` ($0.06 / $0.24) are the cheap alternatives. The web-page reading step (M-42) needs the same check.

## 9. Data sensitivity

Supplier names and prices are commercially sensitive; only item names (no prices, no suppliers) go to the model in step 4. **The internet search (M-42) sends outside the platform only the generic item name and unit**, never the project, supplier, quantity or company data, and only when the engineer asks. Uploaded price lists contain supplier prices and are kept on the platform (not purged with run payloads) until deleted; they are **visible to the Tender team** and only the uploader or an admin can delete them (M-43).

## 10. Prompts

Preamble plus: choose only from the shortlist; do not output a number as a price; say "none" when nothing fits. Prompt version `t5-1`.

## 11. Failure modes

| Failure | Detection | Behaviour |
| --- | --- | --- |
| No price history | Empty result | Flag "no history"; no rate invented |
| Price older than 2 months | Age check | Not used as the price (M-41); **shown as a reference marked "old"** (M-44); the line is flagged "no recent price" with two optional actions for the engineer: **Search the internet** and **Use a price list** (M-42) |
| Web search returns nothing usable | Empty or low-confidence result | The line stays "no recent price"; nothing is invented |
| Uploaded price list unreadable or a row has no ERP Item | Parse or item match fails | The row is listed as "needs an item code" and is not used until the engineer enters one |
| Currency rate missing | ERP lookup | Line flagged "cannot convert", excluded |
| Unit not convertible | Conversion lookup | Flagged; question to the engineer |

## 12. Evaluation

Golden set: breakdown lines with the engineer's accepted rate and its source. Metrics: the chosen rate equals the cited document's rate (must be 100%), agreement with the engineer's accepted rate, similar-item acceptance rate. Threshold: 100% on document fidelity; agreement target agreed with the Tender team after the first run.

## 13. Monitoring

Share of lines with no history; share of lines where the engineer changed the rate; prices older than the limit.

## 14. Acceptance criteria

- [ ] Every shown rate equals the cited ERP document's rate (tested by replay).
- [ ] The model never produces a price.
- [ ] Flags appear for no history, old price and conversions.
- [ ] No ERP write until the new Tender-rates method exists on the ERP and has been reviewed; then rates go to the Tender's rows only, never to a template.

The engineer can start the **internet price search** for one item from the price cell ([tender-price-search.md](tender-price-search.md)); a chosen web price becomes a typed rate flagged "from the internet".

## 15. Open questions

The new ERP method for writing Tender resource rates (prices land on the Tender's rows, M-29). Q19 pricing rules are settled (M-41, M-44, M-45); Q21 model; whether prices older than 2 months and contract rates are shown only as a reference, and whether the 2-month limit also applies to contract rates.

**Open after M-55:** which contract when several exist for a template (latest, or the engineer chooses); the 2-month limit applies to a contract price (M-44, M-59); only Approved contracts count?; the contract price is per template while the breakdown is per item, so it prices the whole subcontract line of a matched template, not a single resource row. The contract read goes through the new ERP method `get_subcontract_rates`, which ignores the contract permission and returns prices only (M-56, [erp/02-get-subcontract-rates.md](../erp/02-get-subcontract-rates.md)).
