"""Arabic text helpers: normalisation, width-aware wrapping, and safe caption text.

The captions are rendered by libass, which shapes Arabic correctly through
HarfBuzz and resolves the paragraph direction through FriBidi. What libass
cannot do is choose where a line breaks, so this module does the wrapping and
keeps every line readable on its own.
"""

from __future__ import annotations

import re
import unicodedata

RLM = "\u200f"  # right-to-left mark
LRM = "\u200e"  # left-to-right mark
TATWEEL = "\u0640"

ARABIC_RANGES = (
    (0x0600, 0x06FF),  # Arabic
    (0x0750, 0x077F),  # Arabic Supplement
    (0x08A0, 0x08FF),  # Arabic Extended-A
    (0xFB50, 0xFDFF),  # Arabic Presentation Forms-A
    (0xFE70, 0xFEFF),  # Arabic Presentation Forms-B
)

ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
EXTENDED_ARABIC_INDIC = "۰۱۲۳۴۵۶۷۸۹"

_DIACRITICS = re.compile("[\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_WHITESPACE = re.compile(r"[ \t\u00a0\u2000-\u200a]+")

# Letter shapes that carry no meaning for matching but change the surface form.
_LETTER_FOLD = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ئ": "ي",
        "ؤ": "و",
        "ة": "ه",
    }
)

_DIGIT_FOLD = str.maketrans(ARABIC_INDIC + EXTENDED_ARABIC_INDIC, "01234567890123456789")

# Relative advance widths used to decide where a caption line should break.
# Arabic letters sit close to one unit, Latin letters and digits are narrower.
_WIDTH_CLASSES = (
    (re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]"), 1.0),
    (re.compile(r"[A-Za-z]"), 0.56),
    (re.compile(r"[0-9\u0660-\u0669\u06f0-\u06f9]"), 0.52),
    (re.compile(r"[\s]"), 0.34),
    (re.compile(r"[.,:;!?،؛؟\-–—…'\"()\[\]/]"), 0.38),
)


def is_arabic_char(char: str) -> bool:
    code = ord(char)
    return any(start <= code <= end for start, end in ARABIC_RANGES)


def has_arabic(text: str) -> bool:
    return any(is_arabic_char(char) for char in text)


def strip_diacritics(text: str) -> str:
    """Remove tashkeel and tatweel: needed for matching, not for display."""
    return _DIACRITICS.sub("", text)


def normalize(text: str) -> str:
    """Fold a string to a stable comparison key (never used for display)."""
    folded = unicodedata.normalize("NFKC", text)
    folded = strip_diacritics(folded).translate(_LETTER_FOLD).translate(_DIGIT_FOLD)
    folded = folded.casefold()
    folded = re.sub(r"[^\w\u0600-\u06ff]+", " ", folded)
    return _WHITESPACE.sub(" ", folded).strip()


def collapse_whitespace(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip()


def to_ascii_digits(text: str) -> str:
    return text.translate(_DIGIT_FOLD)


def to_arabic_digits(text: str) -> str:
    return text.translate(str.maketrans("0123456789", ARABIC_INDIC))


def visual_length(text: str) -> float:
    """Approximate how wide a string looks, in Arabic-letter units."""
    total = 0.0
    for char in text:
        for pattern, width in _WIDTH_CLASSES:
            if pattern.match(char):
                total += width
                break
        else:
            total += 0.6
    return total


def wrap(text: str, max_width: float, max_lines: int = 2) -> list[str]:
    """Wrap one caption into at most ``max_lines`` balanced lines.

    Words are never split. A single word wider than the budget is hard-split,
    which only happens with glued Arabic words and long URLs.
    """
    cleaned = collapse_whitespace(text)
    if not cleaned:
        return []
    budget = max(float(max_width), 1.0)
    if visual_length(cleaned) <= budget:
        return [cleaned]

    words = cleaned.split(" ")
    lines: list[str] = []
    current: list[str] = []
    current_width = 0.0
    for word in words:
        word_width = visual_length(word)
        space = 0.34 if current else 0.0
        if current and current_width + space + word_width > budget:
            lines.append(" ".join(current))
            current = [word]
            current_width = word_width
            continue
        current.append(word)
        current_width += space + word_width
    if current:
        lines.append(" ".join(current))

    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _ellipsize(lines[-1], budget)

    # Balance the lines so the second line is not a single orphan word.
    if len(lines) == 2 and len(lines[1].split(" ")) == 1 and len(lines[0].split(" ")) > 2:
        head = lines[0].split(" ")
        lines = [" ".join(head[:-1]), head[-1] + " " + lines[1]]

    return [line for line in lines if line]


def _ellipsize(line: str, budget: float) -> str:
    trimmed = line
    while trimmed and visual_length(trimmed + "…") > budget:
        trimmed = trimmed[:-1].rstrip()
    return (trimmed + "…") if trimmed else line


def caption_text(lines: list[str]) -> str:
    """Join wrapped lines into an ASS payload.

    Each line gets a leading RLM so a line that starts with a Latin word or a
    number still lays out right to left, the way an Arabic reader expects.
    """
    safe = []
    for line in lines:
        cleaned = line.replace("{", "(").replace("}", ")")
        safe.append(RLM + cleaned if has_arabic(cleaned) else cleaned)
    return "\\N".join(safe)
