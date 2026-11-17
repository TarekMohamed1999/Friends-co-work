"""BOQ line -> Work Item Template candidates, by description, in code with no model (ported from contracting-hub `intake/match_templates.py`).

Scoring is TF-IDF cosine over normalised Arabic and English word tokens and character 4-grams, so "للاساسات" still meets "الأساسات" and
boilerplate counts for little. The template name (the distinctive head of the description) weighs double; numbers are whole tokens weighted x3.
The unit only adjusts the score and never hides a candidate. A client BOQ has no rates (M-22) and templates carry no prices (M-29), so the hub's
rate/cost ratio ordering is not ported. The result also says whether more than one different template fits (`ambiguous`): T2 then asks the
engineer instead of picking (M-27)."""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from app.agents.departments.tender.text import _ARABIC_DIGITS, normalise_text

# BOQ unit (as written) -> ERP UOMs it can be.
UNIT_MAP = {
    "م2": ("SQ-Meter",), "م٢": ("SQ-Meter",), "متر مربع": ("SQ-Meter",), "م مسطح": ("SQ-Meter",),
    "م3": ("Cubic Meter",), "م٣": ("Cubic Meter",), "متر مكعب": ("Cubic Meter",),
    "م ط": ("Meter - L", "Meter"), "مط": ("Meter - L", "Meter"), "متر طولي": ("Meter - L", "Meter"), "م": ("Meter - L", "Meter"),
    "عدد": ("Each",), "نمرة": ("Each",), "نمره": ("Each",),
    "طن": ("TON",), "كجم": ("K.G",), "كيلو": ("K.G",),
    "مقطوعية": ("Lump Sum",), "مقطوعيه": ("Lump Sum",), "مقطوع": ("Lump Sum",),
}
# Measurement phrases at the start of a BOQ description say the unit, not the work.
UNIT_PHRASE = re.compile(r"^\s*(بالمتر|بال?عدد|بالطن|بالكيلو|بالمقطوعيه|بالمقطوعية)[^:\-]{0,25}[:\-]\s*")
VARIANT = re.compile(r"\s*-\s*نوع\s*\d+\s*\(#\d+\)\s*$")
STOPWORDS = set(normalise_text(w) for w in (
    "و في من الى على عن مع او ما لا ان ال هذا هذه التي الذي حسب طبقا للرسومات والمواصفات والفئه تشمل "
    "جميع كل يلزم لنهو العمل اصول الصناعه تعليمات المهندس المشرف المطلوب المطلوبه the and of for to in with as per").split())
NEAR, CHECK = 0.45, 0.28  # score bands, from the first real BOQ (see the hub's tests)
TIE = 0.05  # a clear match must beat the next different template by this much
AMBIGUOUS = 0.15  # a different template within this of the best also fits: the engineer decides (M-27)


@dataclass
class Template:
    name: str
    template_name: str
    uom: str | None
    category: str | None
    description: str

    @property
    def base(self) -> str:
        return VARIANT.sub("", self.template_name or "")


@dataclass
class Candidate:
    template: str
    template_name: str
    uom: str | None
    category: str | None
    score: float
    reasons: list[str] = field(default_factory=list)


@dataclass
class LineMatch:
    boq_item_no: str
    status: str  # "match" | "check" | "none"
    candidates: list[Candidate]
    query: str
    ambiguous: bool = False  # more than one different template fits: ask, do not pick (M-27)
    problems: list[str] = field(default_factory=list)


def numbers_in(text: str) -> list[str]:
    """Sizes and thicknesses tell variants apart ("سمك 6" vs "8"), so numbers are whole tokens, read before normalising. Weighted x3."""
    raw = unicodedata.normalize("NFKC", text).translate(_ARABIC_DIGITS)
    raw = re.sub(r"(?<=\d)[,٫](?=\d)", ".", raw)
    found: list[str] = []
    for n in re.findall(r"\d+(?:\.\d+)?", raw):
        found += ["#" + f"{float(n):g}"] * 3
    return found


def _tokens(text: str) -> list[str]:
    clean = normalise_text(text)
    words = [w for w in re.findall(r"[^\W\d_]+", clean) if w not in STOPWORDS]
    grams: list[str] = []
    for w in words:
        w = re.sub(r"^(وال|بال|كال|فال|لل|ال)", "", w) if len(w) > 4 else w
        padded = f" {w} "
        grams += [padded[i:i + 4] for i in range(max(1, len(padded) - 3))]
    return words + grams + numbers_in(text)


class _Index:
    def __init__(self, documents: list[Counter]):
        df = Counter(t for d in documents for t in d)
        n = len(documents)
        self.idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}
        self.unseen = math.log(n + 1) + 1  # a query token no template has
        self.vectors = [self.vector(d) for d in documents]

    def vector(self, counts: Counter) -> dict[str, float]:
        vec = {t: (1 + math.log(c)) * self.idf.get(t, self.unseen) for t, c in counts.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(t, 0.0) for t, v in a.items())


def unit_uoms(unit: str | None) -> tuple[str, ...]:
    key = normalise_text(unit or "")
    return UNIT_MAP.get(key) or UNIT_MAP.get(key.replace(" ", "")) or ()


def query_text(description: str, parent_text: str = "") -> str:
    """What the line is about: its description without the measurement phrase. A sub-item also carries the head of its parent's text; its own
    words decide ("لزوم حوائط القص") and the parent only says what kind of work it is."""
    text = UNIT_PHRASE.sub("", description)
    if parent_text:
        text = UNIT_PHRASE.sub("", parent_text)[:80] + " " + text + " " + text
    return text


class TemplateMatcher:
    def __init__(self, templates: list[Template]):
        self.templates = templates
        self.index = _Index([Counter(_tokens(t.base) * 2 + _tokens(t.description or "")) for t in templates])
        self.head_numbers = {id(t): set(numbers_in(t.base)) for t in templates}

    @classmethod
    def from_rows(cls, rows: list[dict]) -> "TemplateMatcher":
        """Rows as `list_work_item_templates` returns them: name, template_name, description, uom, category."""
        return cls([Template(r["name"], r.get("template_name") or r["name"], r.get("uom"), r.get("category"), r.get("description") or "") for r in rows])

    def match(self, boq_item_no: str, description: str, unit: str | None = None, parent_text: str = "", top: int = 5) -> LineMatch:
        query = query_text(description, parent_text)
        qvec = self.index.vector(Counter(_tokens(query)))
        query_numbers = set(numbers_in(query))
        uoms = unit_uoms(unit)
        scored = []
        for template, tvec in zip(self.templates, self.index.vectors):
            score = _cosine(qvec, tvec)
            reasons: list[str] = []
            if uoms and template.uom:
                if template.uom in uoms:
                    reasons.append("same unit")
                else:
                    score *= 0.6
                    reasons.append(f"unit differs ({unit} vs {template.uom})")
            conflict = self.head_numbers[id(template)] - query_numbers
            if conflict and query_numbers:  # "انترلوك سمك 8" for a 6 cm line: same words, different item
                score *= 0.75
                reasons.append("sizes differ (" + ", ".join(sorted(n[1:] for n in conflict)) + ")")
            scored.append((score, template, reasons))
        scored.sort(key=lambda s: -s[0])

        groups: dict[str, list] = {}  # one entry per template text; its variants stay together
        for entry in scored:
            groups.setdefault(normalise_text(entry[1].base), []).append(entry)
        candidates: list[Candidate] = []
        for group in sorted(groups.values(), key=lambda g: -g[0][0])[:top]:
            best_score = max(e[0] for e in group)
            for rank, (_score, t, reasons) in enumerate(group):
                extra = list(reasons) + ([f"variant {rank + 1} of {len(group)}"] if len(group) > 1 else [])
                candidates.append(Candidate(t.name, t.template_name, t.uom, t.category, round(min(best_score, 1.0), 3), extra))
        best = candidates[0].score if candidates else 0.0
        head = normalise_text(VARIANT.sub("", candidates[0].template_name)) if candidates else ""
        others = [c for c in candidates[1:] if normalise_text(VARIANT.sub("", c.template_name)) != head]
        second = others[0].score if others else 0.0
        if best >= NEAR and best - second >= TIE and "same unit" in candidates[0].reasons + ([] if uoms else ["same unit"]):
            status = "match"
        elif best >= CHECK:
            status = "check"
        else:
            status = "none"
        problems: list[str] = []
        size_conflict = next((r for r in candidates[0].reasons if r.startswith("sizes differ")), None) if candidates else None
        if size_conflict:  # same words, different size: never a clear match
            status = "check" if status == "match" else status
            problems.append(f"Best template's size differs from the line: {size_conflict[14:-1]}.")
        ambiguous = status != "none" and any(c.score >= max(CHECK, best - AMBIGUOUS) for c in others)
        return LineMatch(boq_item_no, status, candidates[:8], query, ambiguous, problems)

    def search(self, text: str, limit: int = 20) -> list[Template]:
        """Free-text search for the engineer's own pick."""
        qvec = self.index.vector(Counter(_tokens(text)))
        scored = sorted(((_cosine(qvec, v), t) for t, v in zip(self.templates, self.index.vectors)), key=lambda s: -s[0])
        return [t for score, t in scored[:limit] if score > 0.05]
