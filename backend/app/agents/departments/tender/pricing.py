"""T5's price logic, pure functions (docs/agents/tender-pricing.md). Prices are read from ERP documents by code and chosen by code.
The model never produces a number: every rate equals the cited document's rate (times a conversion the engineer can see)."""

from datetime import date, datetime

# (doctype, date field, child doctype) for the price sources of M-41; submitted documents only.
SOURCES = (
    ("Purchase Invoice", "posting_date", "Purchase Invoice Item"),
    ("Purchase Order", "transaction_date", "Purchase Order Item"),
    ("Supplier Quotation", "transaction_date", "Supplier Quotation Item"),
)
BASES = ("average", "last", "lowest")
SPREAD = 0.5  # the highest price this much above the lowest is flagged as a large spread


def parse_date(value) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return datetime.fromisoformat(str(value)[:10]).date()
    except ValueError:
        return None


def age_days(d: date | None, today: date) -> int | None:
    return (today - d).days if d else None


def convert_unit(rate: float, from_uom: str | None, to_uom: str | None, stock_uom: str | None, factors: dict[str, float]) -> tuple[float, bool] | None:
    """The rate per `to_uom`. `factors` maps a UOM to how many stock units it holds (the Item's UOM conversions). Returns (rate, converted) or
    None when the units cannot be related, so the price is left out and flagged instead of guessed."""
    if not from_uom or not to_uom or from_uom == to_uom:
        return rate, False
    f = {**{stock_uom: 1.0}, **factors} if stock_uom else dict(factors)
    if from_uom in f and to_uom in f and f[from_uom] and f[to_uom]:
        return rate / f[from_uom] * f[to_uom], True
    return None


def pick_rate(docs: list[dict], basis: str) -> tuple[float | None, list[str]]:
    """The rate by basis among the usable documents (not old, convertible). Returns (rate, names of the documents it rests on)."""
    usable = [d for d in docs if not d.get("old") and d.get("rate_base")]  # a rate of 0 is no price (an unpriced order line)
    if not usable:
        return None, []
    if basis == "last":
        d = max(usable, key=lambda x: x.get("date") or "")
        return d["rate_base"], [d["doc"]]
    if basis == "lowest":
        d = min(usable, key=lambda x: x["rate_base"])
        return d["rate_base"], [d["doc"]]
    return round(sum(d["rate_base"] for d in usable) / len(usable), 4), [d["doc"] for d in usable]


def flags_for(docs: list[dict], rate: float | None) -> list[str]:
    out = []
    usable = [d for d in docs if not d.get("old") and d.get("rate_base")]
    if not docs:
        out.append("no history")
    elif not usable:
        out.append("no recent price")
    if any(d.get("source") == "Price list" for d in usable):
        out.append("price list")
    if any(d.get("listed_old") for d in usable):
        out.append("price list is older than the limit")
    if any(d.get("source") == "Tender rate" for d in usable):
        out.append("rate from an earlier Tender")
    if any(d.get("converted_currency") for d in usable):
        out.append("currency converted")
    if any(d.get("converted_unit") for d in usable):
        out.append("unit converted")
    if any(d.get("unconvertible") for d in docs):
        out.append("a price in an unrelated unit was left out")
    if len(usable) > 1:
        lo, hi = min(d["rate_base"] for d in usable), max(d["rate_base"] for d in usable)
        if lo > 0 and hi / lo - 1 >= SPREAD:
            out.append("large spread between prices")
    return out


def recompute(item: dict) -> dict:
    """After the engineer changed the basis or typed a rate: the rate follows from the cited documents again (never from the client)."""
    basis = item.get("basis")
    if basis in BASES:
        item["rate"], item["rate_docs"] = pick_rate(item["docs"], basis)
        item["manual"] = False
    elif basis == "manual":
        item["manual"] = True
        item["rate_docs"] = []
        item["flags"] = [f for f in item["flags"] if f != "manual rate"] + ["manual rate"]
    item["flags"] = [f for f in item["flags"] if f not in ("no history", "no recent price")] if item.get("rate") is not None else item["flags"]
    return item
