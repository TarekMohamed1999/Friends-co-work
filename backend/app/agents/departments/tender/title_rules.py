"""Template title checks (ported from contracting-hub `intake/template_summary.py`; rules in `template_rules.md`, M-30).

The model writes the title; this module holds it to the rules that code can check: every number is in the source text, at most 120
characters, no boilerplate, one line, and the ERP code `WI-` + name fits 140. Pure functions, no model calls."""

import difflib
import re
import unicodedata
from pathlib import Path

from app.agents.departments.tender.text import _ARABIC_DIGITS, normalise_text, western_digits  # noqa: F401 - western_digits is part of this API

RULES_FILE = Path(__file__).with_name("template_rules.md")
MAX_LENGTH = 120  # the ERP name must fit 140 with the "WI-" prefix (M-30)
CODE_LENGTH = 140
CODE_PREFIX = "WI-"
BOILERPLATE = ("حسب الرسومات", "طبقا للمواصفات", "طبقاً للمواصفات", "اصول الصناعه", "أصول الصناعة", "وكل ما يلزم",
               "والفئه تشمل", "والفئة تشمل", "والبند يشمل", "و البند يشمل", "بالمتر المكعب", "بالمتر المسطح", "بالمتر الطولي", "بالعدد")
UNIT_PHRASES = (
    (r"بال?متر\s*ال?مكعب|م\s*3\b|م٣", "Cubic Meter"),
    (r"بال?متر\s*ال?(مسطح|مربع)|م\s*2\b|م٢", "SQ-Meter"),
    (r"بال?متر\s*ال?طول[يى]|م\s*\.?\s*ط\b", "Meter - L"),
    (r"بال?عدد|بالمي[هة]", "Each"),
    (r"بالمقطوعي[هة]|مقطوعي[هة]", "Lump Sum"),
    (r"بالطن", "TON"),
)
UOMS = ("Cubic Meter", "SQ-Meter", "Meter - L", "Each", "Lump Sum", "TON", "K.G")
CONNECTORS = set(normalise_text(w) for w in (
    "توريد وعمل وتركيب وصب وبناء لزوم من على في مع الى ذو ذات بسمك سمك سماكه مقاس بمقاس عرض ارتفاع طول بطول "
    "محتوى بمحتوى اسمنت اجهاد متوسط تسليح شامل شامله نوع لكل او و").split())
# Wording that ties a template to one project: a hint for the reviewer, not a rule break ("لزوم الحمامات" can be a real specification).
PROJECT_WORDING = re.compile(
    r"(لزوم\s+|ب|ل)?(غرف[ةه]?|ال?طرقات|ال?ممرات|ال?معامل|ال?مكاتب|ال?[اإ]دار[ةه]|ال?دور\s+ال?\S+|ال?مبن[ىي]\s+\S+)"
    r"|نموذج\s*\(?\s*[A-Za-zء-ي]{0,3}\s*-?\d+\)?"
    r"|مهندس\s+ال?عملي[ةه]|ال?مهندس\s+ال?مشرف|ال?[اإ]ستشار[يى]")


def rules_text() -> str:
    """The rules the model receives: the hub's file up to its pricing section, which belongs to the breakdown, not to titles."""
    text = RULES_FILE.read_text(encoding="utf-8")
    return text.split("\n## 6.", 1)[0].rstrip()


def numbers(text: str) -> set[str]:
    """Numbers as written, comparable across digit sets and separators: "٢.٥" / "2,5" / "2.5" -> "2.5"; "١١٠" -> "110"."""
    raw = unicodedata.normalize("NFKC", text or "").translate(_ARABIC_DIGITS)
    raw = re.sub(r"(?<=\d)[,٫](?=\d)", ".", raw)
    return {f"{float(n):g}" for n in re.findall(r"\d+(?:\.\d+)?", raw)}


def title_digits(text: str) -> str:
    """One digit style in names, so they can be searched: ١٢ -> 12, ٢٫٥ -> 2.5."""
    text = unicodedata.normalize("NFKC", text).translate(_ARABIC_DIGITS)
    return re.sub(r"(?<=\d)٫(?=\d)", ".", text)


def unit_from_text(description: str) -> str | None:
    for pattern, uom in UNIT_PHRASES:
        if re.search(pattern, description or ""):
            return uom
    return None


def unknown_words(summary: str, source: str) -> list[str]:
    """Title words that are not in the source text: usually a reworded connector, sometimes a typo. A hint for the reviewer."""
    text = normalise_text(source)
    words = []
    for word in re.findall(r"[^\W\d_]{4,}", normalise_text(summary)):
        stem = re.sub(r"^(وال|بال|كال|فال|لل|ال|و|ب)", "", word)
        if word in CONNECTORS or stem in CONNECTORS or word in text or (len(stem) >= 3 and stem in text):
            continue
        words.append(word)
    return words


def check(title: str, source: str) -> list[str]:
    """Hard rule breaks in a title; empty when it passes. A title with any of these cannot be approved (spec T3 §7)."""
    text = (title or "").strip()
    if not text:
        return ["empty title"]
    problems = []
    extra = numbers(text) - numbers(source)
    if extra:
        problems.append("numbers not in the BOQ text: " + ", ".join(sorted(extra)))
    if len(text) > MAX_LENGTH:
        problems.append(f"longer than {MAX_LENGTH} characters ({len(text)})")
    elif len(CODE_PREFIX + text) > CODE_LENGTH:
        problems.append(f"the ERP code is longer than {CODE_LENGTH} characters")
    clean = normalise_text(text)
    for phrase in BOILERPLATE:
        if normalise_text(phrase) in clean:
            problems.append(f'contains boilerplate "{phrase}"')
    if "\n" in text:
        problems.append("more than one line")
    return problems


def check_description(general: str, source: str) -> list[str]:
    """Rule breaks in a general description (rules §2a): it may not carry a number the source does not have."""
    extra = numbers((general or "").strip()) - numbers(source)
    return ["description numbers not in the BOQ text: " + ", ".join(sorted(extra))] if extra else []


def project_wording(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(0).strip() for m in PROJECT_WORDING.finditer(text or "")))


def hints(title: str, general: str, source: str) -> list[str]:
    """Things for the reviewer to look at; none of them blocks approval."""
    out = [] if (general or "").strip() else ["no general description from the model: the BOQ text is used"]
    if words := unknown_words(title, source):
        out.append("words not in the BOQ text: " + ", ".join(words))
    if wording := project_wording(title) or project_wording(general):
        out.append("project-specific wording: " + ", ".join(wording))
    return out


def near_duplicates(title: str, existing: list[str], cutoff: float = 0.9) -> list[str]:
    """Existing template names that are the same as, or nearly identical to, `title` (M-31). A difference in a number is a different item."""
    mine = normalise_text(title)
    nums = numbers(title)
    out = []
    for name in existing:
        other = normalise_text(name)
        if not other or numbers(name) != nums:
            continue
        if other == mine or difflib.SequenceMatcher(None, mine, other).ratio() >= cutoff:
            out.append(name)
    return out
