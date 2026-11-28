# User guide: the Tender tab

For Tender engineers. Arabic version: [06-user-guide-tender.ar.md](06-user-guide-tender.ar.md). Nov 17, 2026 · Sprint 2.

## What it does for you

You give it a client's BOQ. It reads every line, finds the Work Item Template that already exists for it (or proposes a new one with a breakdown into materials, labour, subcontract and equipment), and prices the items from the company's recent purchases and contracts. **You review and approve; nothing is written to the ERP until you confirm.**

## The quick way: "BOQ to Tender"

1. Open the **Tender** tab and choose **BOQ to Tender** (the highlighted card).
2. Upload the BOQ (Excel, ODS, CSV, PDF or a photo/scan). Add the Tender name if you already have it, for example `TND-2026-00001`. Press **Run**.
3. Watch the step line across the top: reading the BOQ, matching templates and preparing breakdowns, pricing. If the agent needs a decision (two templates fit, a unit is unclear, a foreign currency rate), a question card appears: answer it and the run goes on.
4. Review the package (below). Approve what is right, fix what is not.
5. **Push approved** creates the templates you approved (after a confirmation that lists exactly what will be created). **Add all to Tender** puts every BOQ line that now has a template on the Tender, in one step, after a second confirmation.

A step you are not allowed to run is shown as "left out"; if a step fails, the steps before it stay available and the page says why.

## Reviewing the package

- **Each BOQ line** shows the template found. A line with a close but not identical match is **offered, never taken**: pick it yourself or choose another.
- **A new template is a card per work item**: the title, the BOQ text, the unit, then four sections, **Materials, Labour, Subcontract, Equipment**, each with its lines, quantity per unit and where the line came from ("similar template", "model knowledge, check"). Edit a quantity, remove a line or add one to that section. A line the agent suggested also shows **Basis**: the unit it used and how it got the quantity (for example "350 kg/m3 / 50 kg = 7 bags", "1.05 m2 incl. 5% waste"). A basis starting with "assumed:" means the BOQ text did not fix the figure: check it first. The basis is the agent's reasoning, not a company norm; the ERP item's own unit still applies when you push.
- **"Suggested item"**: for an item the model proposed, the agent searches the ERP's real items and shows the best match with the reason. Check it and press **Accept this item**; nothing is taken for you.
- **A red line with "no item found in the ERP"** blocks the push. Pick one of the nearest items, or type the code of an item that exists. The agents never create Items.
- **Breakdown style, per item:** for each BOQ line with no template the agent asks how that item is done: **self implementation** or **subcontract** (or "for all remaining items"; you can also type `self` or `subcontract` on the form to skip the questions). The style leans the breakdown: the agent follows how your existing templates of that kind balance materials, labour, subcontract and equipment. Items appear on the page **one after another** as they are done.
- **Consistency:** after the breakdowns are built, an internal reviewer compares similar items (for example the same concrete in two grades) and makes their breakdowns near-similar. The item card lists what it changed and why; press **Undo these changes** to get the original back. When it changes a quantity it also writes the new basis on the line, and it does not touch a difference the basis already explains (for example a richer mix).
- **After a push**, the item shows **"Sent to ERP as template: <name>"**, turns green and is locked; the header counts how many are sent. Fixing a breakdown warning unlocks Approve and Push at once: there is no separate Save step, Push saves for you.
- **Tick the lines you approve**, or use **Approve all without flags**: it ticks only the clean lines, so your time goes to the flagged ones. Save before you push.
- **Prices**: for each item you see **only the final rate**, how it was chosen (average by default, or last, lowest, or a rate you type) and flags such as "no recent price" or "currency converted". You do not see suppliers, documents or the individual prices behind a rate: that is by design. Prices older than 2 months are not used. Subcontract rates come from approved subcontract contracts. Labour, equipment and subcontract items with no contract use the rate on **earlier Tenders** (flag "rate from an earlier Tender"). For an item with no price, press **Search the internet** in its price: only the item name and unit are sent, and you get a few prices with the page they came from. Check the page, then **Use this price** (it becomes a rate you typed, flagged "from the internet"); nothing is chosen for you.
- Templates are created at **rate 0**: prices belong to the Tender, not the template.

## The chat

The **Chat** tab understands plain words. Ask "what can you do?", or attach a BOQ and say "price this": the chat starts the right agent for you and shows a card to open the run. It can also tell you how a run is going. It never shows prices and never changes the ERP; what it starts is your own run, and you approve everything as usual. If it says it is not switched on, ask the administrator.

## The Inventory tab

Open **Inventory** in the Tender tab and add whatever is relevant to your work: price lists, previous projects' breakdowns, rate analyses, specifications, supplier quotations. Choose the **type** of each document (and, for a price list, the supplier). The agents find the relevant passages themselves when they run: the breakdown agent shows **"Based on: …"** on an item, and the pricing agent uses price lists as a price source (a list counts even when older than two months, with a flag). The Inventory also keeps **the templates you approved and pushed**, so later runs learn from them; you can turn off or delete any entry. Scanned PDFs are read page by page if the administrator gave the indexer a model that can read images.

## Using one agent alone

The other cards in the Tender tab run a single step: **BOQ parser**, **BOQ breakdown engineer** (paste lines or use a parser run), **BOQ pricing**, **Template titles**. Use them to redo one step.

## Correcting a result

On any agent page you can type a correction in the chat ("line 5 is a wall, not a slab"); the agent redoes its answer and keeps the earlier version in the version list. Inline edits on the review screen work without the chat.

The platform quietly remembers your corrections, approvals and the ERP items you pick, so that later versions of the agents can suggest better and cheaper answers. Today this only records; nothing changes in what you see, and nothing is used without your approval.

## What the agents never do

They never write to the ERP on their own, never create Items, never show purchase or contract prices, and never guess a quantity: a value they cannot find is reported as not found. Every figure comes from your file or the ERP.

## When something looks wrong

Check the plan line and the question card first. "The agent is not switched on" or "You are not allowed" means the administrator must enable it or grant you the right. "The pricing reader account is not set up" means prices cannot be read until the ERP administrator creates that account. Anything else: tell the administrator the time and the BOQ name.
