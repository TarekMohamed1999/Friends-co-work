# ERP method spec: `get_subcontract_rates`

Nov 17, 2026 · Tarek Mohamed · Status: **WITHDRAWN (M-58): the pricing agent reads contracts with a platform service account, so this method is not needed** · Needed by: the Tender pricing agent (T5), [agent spec](../agents/tender-pricing.md), decisions M-55 and M-56 · App: `contracting`, external API v1

## 1. Why

The unit price on a Subcontractor Contract line is the price for the subcontract part of a Tender line (M-55). Tarek decided the agent may use it **even though the Tender roles have no permission on Subcontractor Contract** (M-56). The platform never uses a privileged ERP account: every ERP call runs as the signed-in user. So the exception is made **inside the ERP**, in one narrow method that reads contracts without the caller's contract permission and returns only the prices, nothing else.

## 2. What exists (read on 17 Nov 2026)

A contract line (`Contractor Contract Item`) holds `work_item_template`, `uom`, `qty`, `unit_price`, `pricing_mode` (`Total` or `Components`), `amount`, `tender_unit_cost`. Example: Subcontractor-CONTRACT-2026-00034, template "concrete 300", 20 Cubic Meter at `unit_price` 500 (Approved, submitted). `tender_unit_cost` is the Tender's internal cost and must **not** be returned. `list_subcontractor_contracts` and `get_subcontractor_contract_view` need contract permission, which the Tender roles lack (403).

## 3. Requirements

| ID | Requirement |
| --- | --- |
| R1 | New whitelisted GET method `get_subcontract_rates(templates, states=None, limit=None)` in `v1.py`. `templates` is a list (JSON string or list) of Work Item Template V2 names, at most 200. |
| R2 | Allowed only for a user who may read Work Item Template V2 or Tender (the Tender roles); any other user gets a permission error. The contract itself is read with permission checks switched off (`ignore_permissions`), for this method only. |
| R3 | Returns, per template, up to `limit` (default 5, at most 20) contract lines, newest contract first, each with **only**: `template`, `contract` (name), `contract_date`, `workflow_state`, `uom`, `unit_price`, `pricing_mode`. **Nothing else**: no contractor, project, quantity, amount, `tender_unit_cost`, payment terms or resource rows. |
| R4 | `states` filters on `workflow_state` (default: Approved, submitted contracts only, `docstatus` 1). Cancelled and draft contracts are never returned unless asked for in `states`. |
| R5 | Read only: it changes nothing and has no side effects. |
| R6 | Documented in the v1 module docstring; the permission exception is named in the method's docstring so a reviewer sees it. |

## 4. Open questions (Tarek)

1. When several contracts price one template: the platform shows the newest first and the engineer chooses (proposed), or only the newest?
2. Does the 2-month age limit (M-44) apply to a contract price? (Proposed: no; the contract date is shown and a price older than the limit carries a visible "old contract" warning.)
3. Approved only (proposed), or Draft contracts too?
4. Is it acceptable that any Tender-role user sees contract unit prices through this method? (It is the effect of M-56.)

## 5. Test cases

An Approved contract line is returned with exactly the seven fields; a Draft or Cancelled one is not; a user with no Tender role is refused; `tender_unit_cost`, contractor and amounts never appear in the reply; a template with no contract returns an empty list; more than 200 templates is refused.
