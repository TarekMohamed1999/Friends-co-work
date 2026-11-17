"""BOQ unit text -> ERP UOM (ported from contracting-hub `intake/item_map.py`, extended).

The BOQ says "م3" or "م.ط" or "عدد"; ERPNext needs one of its own UOM names. A unit with no match is not guessed: the parser asks the
engineer, once per distinct unit per BOQ (M-24)."""

import difflib
import re

from app.agents.departments.tender.text import normalise_text

# Unit as written (normalised, spaces removed) -> ERP UOM names to try, in order. The first one the ERP has is used.
SYNONYMS: dict[str, tuple[str, ...]] = {
    "م3": ("Cubic Meter",), "مكعب": ("Cubic Meter",), "متر مكعب": ("Cubic Meter",), "m3": ("Cubic Meter",), "cum": ("Cubic Meter",),
    "م2": ("SQ-Meter",), "مسطح": ("SQ-Meter",), "متر مسطح": ("SQ-Meter",), "m2": ("SQ-Meter",), "sqm": ("SQ-Meter",),
    "مط": ("Meter - L",), "م": ("Meter - L",), "متر": ("Meter - L",), "متر طولي": ("Meter - L",), "m": ("Meter - L",), "rm": ("Meter - L",),
    "عدد": ("Each", "Nos"), "نمره": ("Each", "Nos"), "قطعه": ("Each", "Nos"), "nos": ("Nos", "Each"), "no": ("Nos", "Each"), "each": ("Each", "Nos"),
    "كجم": ("K.G",), "كيلو": ("K.G",), "كيلوجرام": ("K.G",), "kg": ("K.G",),
    "طن": ("TON",), "ton": ("TON",), "tons": ("TON",),
    "مقطوعيه": ("Lump Sum",), "lumpsum": ("Lump Sum",), "ls": ("Lump Sum",),
    "لتر": ("Litre", "Liter"), "l": ("Litre", "Liter"),
}


def _canon(unit: str | None) -> str:
    """'Cubic-Meter', 'Cubic Meter' and 'cubic meter' are one unit."""
    return re.sub(r"[\s\-_.]+", "", (unit or "").lower())


def _key(text: str) -> str:
    return normalise_text(text).replace(" ", "").split("/")[0]  # "طن / عدد" -> طن


def match_uom(text: str | None, known: list[str]) -> str | None:
    """The ERP UOM for a BOQ unit, or None. `known` is the list of UOM names in use in the ERP; when it is empty (the list could not be
    read) the first synonym is returned unchecked and the ERP checks it when the template is created."""
    if not text or not text.strip():
        return None
    by_canon = {_canon(k): k for k in known}
    candidates = SYNONYMS.get(_key(text)) or SYNONYMS.get(normalise_text(text)) or ()
    for c in candidates:
        if not known:
            return c
        if _canon(c) in by_canon:
            return by_canon[_canon(c)]
    return by_canon.get(_canon(text))  # the BOQ already uses the ERP's own name


def closest(text: str, known: list[str], n: int = 5) -> list[str]:
    """ERP units to offer when a unit has no match: the synonym candidates the ERP has first, then the nearest spellings."""
    out: list[str] = []
    by_canon = {_canon(k): k for k in known}
    for c in SYNONYMS.get(_key(text)) or ():
        if _canon(c) in by_canon and by_canon[_canon(c)] not in out:
            out.append(by_canon[_canon(c)])
    for c in difflib.get_close_matches(_canon(text), list(by_canon), n=n, cutoff=0.4):
        if by_canon[c] not in out:
            out.append(by_canon[c])
    return (out + [k for k in known if k not in out])[:n]
