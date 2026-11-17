# Agent Spec: Tender: Inventory indexer (internal, hidden)

Nov 17, 2026 · Tarek Mohamed · Status: built (M-70) · Code `agents/departments/tender/indexer.py` · Hidden agent: no card, users never start it; the Inventory upload, reindex and approved-push precedents start it for the user

## 1. Purpose
Read one Inventory document, split it into passages, embed them, and for price lists read the price rows.

## 2. Steps
| # | Step | Done by | Detail |
| --- | --- | --- | --- |
| 1 | Read | Code | Spreadsheets: rows grouped into passages of about 700 characters, each starting with the sheet name and its header. Text PDFs: page text in overlapping passages. A PDF with no text layer (a scan) is **read page by page by the indexer's own model** (it must be able to read images; each page's text is kept in the run so a retry costs nothing); a text-only model gives the plain reason "choose a model that can read images" and the document is marked "not indexed". An approved-push precedent carries its own text |
| 2 | Embed | Gateway | `inventory.embedding_model` (default `openai/text-embedding-3-small`, 1536 dimensions), batches of 64, zero retention, caps and usage as for any model call; the vectors are not kept in the call log |
| 3 | Price rows | Code, model fallback | Price lists and supplier quotations: the item, unit and price columns are found by their words (English and Arabic); if not, one model call maps them. Rows with no item or no usable price are counted as bad, never guessed. The currency, supplier and date come from the form or the model |

## 3. Safety
Writes only to the Inventory tables. A failure marks the document "not indexed" with a plain reason. Reindexing replaces the old passages.
