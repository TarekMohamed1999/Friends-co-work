"""Arabic-aware text normalisation shared by the Tender tools (ported from contracting-hub `intake/vote.py`)."""

import re
import unicodedata

_DIACRITICS = re.compile(r"[ً-ٰٟـ]")  # harakat, superscript alef, tatweel
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def western_digits(value: str) -> str:
    return value.translate(_ARABIC_DIGITS)


def normalise_text(value: str | None) -> str:
    """Comparable form: NFKC, Western digits, no diacritics, one spelling of the letters people write several ways, one space."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).translate(_ARABIC_DIGITS)
    text = _DIACRITICS.sub("", text)
    text = re.sub("[إأآٱ]", "ا", text).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    text = re.sub(r"[\s/\\.\-_،,]+", " ", text)
    return text.strip().lower()
