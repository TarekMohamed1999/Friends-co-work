# Work Item Template rules

The one method for creating Work Item Templates V2, used by both the
contracting-hub app (it is the model's instructions, read verbatim) and the
`erpnext-work-item-template-loader` agent skill. Agreed with the user on
2026-10-22; pricing rules come from that skill.

## 1. What a template is

- **Source:** the "Breakdown STR & Arch" sheet of the client workbook. It is a
  library: build a template for every priced block, used in the current BOQ
  or not.
- **One template per distinct breakdown block, priced for ONE unit.** The
  block's "الكمية بالمقايسة" is ignored.
- `description` is the block's text made **general** (section 2a): the
  same words, specifications and numbers, without the project-specific
  wording.
- `template_name` is the **summary** (section 2), also general.

## 2. The summary (template_name)

The summary names the item so that it can be told apart from every other
template, without the boilerplate.

**Keep:**
- the work: توريد وعمل / توريد وتركيب / توريد وصب / حفر / ردم …
- the material and the element or use: خرسانة مسلحة لزوم الأسقف، طوب طفلي مثقب، رخام جلالة …
- **every specification**:
  - reinforcement kg/م3;
  - stress / grade kg/سم2;
  - cement content kg/م3;
  - thickness;
  - size or dimensions;
  - model, type or brand;
  - finish, colour, layers, depth.

**Drop:**
- measurement phrases at the start: "بالمتر المكعب :", "بالمتر المسطح -", "بالعدد" …
- "حسب الأبعاد الموضحة بالرسومات …";
- "طبقاً للمواصفات الفنية وأصول الصناعة";
- "والبند / والفئة تشمل … وكل ما يلزم لنهو العمل";
- inspection, approval and sample clauses.

**Write:**
- **Every number must appear in the block**: in its description or in its
  own line names (a thickness such as "فينيل سمك 2مم" is often given only in
  a line). Copy it exactly; never correct, round or convert it. A summary
  with a number found in neither is rejected.
- Expand abbreviations: خ.ع → خرسانة عادية, خ.م → خرسانة مسلحة.
- Units as كجم/م3, كجم/سم2, سم, مم, م.
- Western digits in names (١٢ → 12); the value never changes.
- Words from the block (description and line names); the app flags any other
  word for the reviewer.
- Arabic, one line, **at most 120 characters, counting spaces**. This is a
  hard limit: the ERP saves the name as the template name and as the item
  code "WI-" + name, and both must fit in 140 characters. When a summary is
  too long, shorten the wording (drop connectors and repeated words), never
  a specification or a number. A longer name cannot be created.

Example:

> بالمتر المكعب توريد وعمل خرسانة مسلحه لزوم الاسقف الخرسانية (بمتوسط تسليح 110 كجم/م3) حسب الأبعاد الموضحة بالرسومات التنفيذية،على أن تحقق الخرسانة رتبه لا تقل عن 350 كجم/سم2 … بمحوى اسمنتي بورتلاندي 400 كجم/3 … و البند يشمل الشدات و الفرم …

becomes

> توريد وعمل خرسانة مسلحة لزوم الأسقف بمتوسط تسليح 110 كجم/م3 اجهاد 350 كجم/سم2 محتوى أسمنت 400 كجم/م3

## 2a. General, not project-specific

A template is reused across projects. Its name and description describe
the work, never where it goes in this project. The engineer writes the
project's wording on the Tender line, which keeps the BOQ line's own text.

**Drop** from the name and the description:
- where the work goes in the project: rooms, spaces, floors, buildings,
  zones, e.g. "لزوم غرف الإدارة", "لزوم الطرقات", "بالمعامل", "بالدور الأرضي",
  "لمبنى الخدمات";
- the project's drawing and schedule codes: "نموذج D10", "نموذج ب2", "ش1",
  "حسب جدول الأبواب";
- the project's, the client's or the consultant's name; "مهندس العملية",
  "المهندس المشرف", "الاستشاري" clauses.

**Keep**, because they change the method or the cost:
- the element: لزوم الأسقف / الأعمدة / القواعد / الحوائط / السلالم /
  الأرضيات / الواجهات;
- inside or outside (داخلي / خارجي), wet areas when the specification
  depends on it;
- every size, thickness, grade, model, brand and finish (section 2).

In the description, only drop the project wording; keep every other word
as written. A number may be dropped only with the wording it belongs to
(e.g. a room number); every specification number stays.

Example: "توريد وتركيب باب خشب موسكي نموذج ب14 مقاس 1.00×2.20 م لزوم غرف
الإدارة" becomes "توريد وتركيب باب خشب موسكي مقاس 1.00×2.20 م".

## 3. No duplicates

- **Same text, same lines.** Two blocks with the same normalised
  description and the same priced lines are ONE template. The repeats are
  recorded as aliases of the first.
- **Same summary, different lines or total.** Look for what tells them
  apart, such as a size, model or thickness in the block's line names or
  units, and put it in the summary. A project location or drawing code
  never tells them apart (section 2a). Only if nothing distinguishes them,
  append " - نوع n" in block order.
- **Already in the ERP.** Before creating a template, look up the ERP:
  - the same name with the same description and the same total → reuse it;
  - the same name with different content → the new block is a variant (rule
    above).

## 4. Sub-items (أ / ب / ج / د)

- A BOQ item with sub-items is one family. Each sub-item shares the parent's
  summary and adds its differentiator: "خرسانة مسلحة … - لزوم الأعمدة".
- **Each sub-item keeps its own cost**, from its own breakdown block.
- When a BOQ is matched to templates, a sub-item line is looked up as
  parent summary + its own differentiator. The Tender line's description is
  the sub-item's own text.

## 5. Unit and category

**Unit.** Take it from the description:

| Description says | UOM |
|---|---|
| بالمتر المكعب, م3 | Cubic Meter |
| بالمتر المسطح / المربع, م2 | SQ-Meter |
| بالمتر الطولي, م.ط | Meter - L |
| بالعدد | Each |
| بالطن | TON |
| بالكيلو | K.G |
| بالمقطوعية | Lump Sum |

When the description has no unit, propose one from the lines and mark it
for review.

**Category.** Match keywords on the summary first, then on the description,
with word boundaries (so "رطوبة" is not masonry).

## 6. Pricing (from the loader skill)

- **Line amount = the sheet's G value.** qty_per_unit = G ÷ the rate in the
  ERP item's stock UOM.
- **Map a material line by the materials-sheet row its price refers to**
  ('materials - subc.'!D$N), followed through =D<row> links. If the line's
  own name disagrees, the referenced row wins; note the mismatch.
- **Split composite prices into their components:**
  - mortar, which is cement + sand + water;
  - =Da+(Db*Eb)+… formulas;
  - a reference to another block's total.

  A pattern that cannot be split is held, never guessed.
- **Concrete:**
  - Concrete priced next to a reinforcing-steel line is PLAIN concrete of the
    same stress: plain + steel = reinforced.
  - Code concrete by stress:

    | Stress | Code |
    |---|---|
    | 150 | 105020003 |
    | 200 | 105020004 |
    | 250 | 105020005 |
    | 300 | 105020006 |
    | 350 | 105020007 |
    | 400 | 105020015 |
    | 450 | 105020029 |
    | Sulphate-resisting 250 | 105020011 |
    | Sulphate-resisting 400 | 105020014 |

  - Two mixes never share one code.
- **Conversions:**
  - rebar is 105050005 in TON: a kg line has its rate ×1000 and qty ÷1000;
  - packs (bag, roll, bucket) are divided by the pack size.
- **Never guess an item code.** Every material maps to an ERP Item that a
  person has confirmed once (the materials mapping). Labour and subcontract
  lines use an Item of that name in the Labor or Subcontractors Items group,
  created when missing.
- **The template's total must equal the block's TOTAL ITEM DIRECT BUDGET
  (±0.05).** Otherwise the template is held, with the reason.
