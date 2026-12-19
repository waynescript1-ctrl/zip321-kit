"""Text safety warnings for the memo, label and message of a payment request.

ZIP 321 lets a link carry free text: ``memo`` (bytes, usually UTF-8), ``label``
(the recipient's name) and ``message``. A wallet shows that text next to the
amount, so it is a place to mislead the payer. None of this makes a link invalid
under ZIP 321; these are warnings, and the link still parses.

* ``TEXT_BIDI_CONTROL``: a bidirectional control character (U+202A-202E,
  U+2066-2069) can reorder what is displayed, e.g. show "zcash" for "hsacz".
* ``TEXT_INVISIBLE_CHAR``: a zero-width, invisible or control character
  (U+200B, U+FEFF, U+00AD, tag characters ...) hides text or splits a word so
  that it compares unequal while looking the same. A zero-width joiner between
  two emoji and a zero-width non-joiner inside Arabic or Indic text are allowed.
* ``TEXT_MIXED_SCRIPT``: one word mixes Latin, Cyrillic or Greek letters
  ("Zсash" with a Cyrillic "с" looks like "Zcash").
* ``TEXT_EMBEDDED_ADDRESS``: the text contains a Zcash address or a
  ``zcash:`` link ("send the rest to t1..."), a classic phishing pattern: the
  payer copies an address from the text instead of paying the link's own one.
* ``LABEL_TOO_LONG``: a label longer than ``LABEL_MAX`` characters can push the
  real recipient off a small screen.

``web/zip321.js`` has the same rules (``textSafetyIssues``); a test keeps both
identical. Character classes are explicit code point ranges, not the Unicode
database, so Python and JavaScript agree whatever their Unicode version.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .uri import PaymentRequest

LABEL_MAX = 64
CODES = ("TEXT_BIDI_CONTROL", "TEXT_INVISIBLE_CHAR", "TEXT_MIXED_SCRIPT", "TEXT_EMBEDDED_ADDRESS", "LABEL_TOO_LONG")

_BIDI = frozenset(range(0x202A, 0x202F)) | frozenset(range(0x2066, 0x206A))
_INVISIBLE_RANGES = (
    (0x0000, 0x0008), (0x000B, 0x000C), (0x000E, 0x001F), (0x007F, 0x009F),
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160),
    (0x17B4, 0x17B5), (0x180B, 0x180F), (0x200B, 0x200F), (0x2060, 0x2064),
    (0x206A, 0x206F), (0x3164, 0x3164), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0),
    (0xFFF9, 0xFFFB), (0x1D173, 0x1D17A), (0xE0000, 0xE007F),
)
_LATIN = ((0x41, 0x5A), (0x61, 0x7A), (0xAA, 0xAA), (0xBA, 0xBA), (0xC0, 0xD6), (0xD8, 0xF6), (0xF8, 0x24F),
          (0x1E00, 0x1EFF), (0x2C60, 0x2C7F), (0xA720, 0xA7FF), (0xFF21, 0xFF3A), (0xFF41, 0xFF5A))
_CYRILLIC = ((0x400, 0x52F), (0x1C80, 0x1C8F), (0x2DE0, 0x2DFF), (0xA640, 0xA69F))
_GREEK = ((0x370, 0x373), (0x376, 0x377), (0x37B, 0x37D), (0x37F, 0x37F), (0x386, 0x386), (0x388, 0x3FF), (0x1F00, 0x1FFF))
_SCRIPTS = (("Latin", _LATIN), ("Cyrillic", _CYRILLIC), ("Greek", _GREEK))
_COMBINING = (0x300, 0x36F)

# re.ASCII: the classes below are ASCII and IGNORECASE must not fold e.g. U+212A KELVIN SIGN to "k" (JavaScript does not)
_LINK_OR_BECH32_RE = re.compile(
    r"zcash:|(?<![0-9A-Za-z])[tuz][a-z]{0,16}1[02-9ac-hj-np-z]{38,}(?![0-9A-Za-z])",  # zs1, u1, utest1, tex1 ... (QR codes upper-case them)
    re.I | re.ASCII,
)
_BASE58_RE = re.compile(r"(?<![0-9A-Za-z])t[1-9A-HJ-NP-Za-km-z]{34}(?![0-9A-Za-z])", re.ASCII)  # t1, t3, tm, t2: case matters


def _embedded_address(text: str) -> str | None:
    """The first zcash: link or address-looking string in ``text`` (the earlier one; on a tie the first pattern)."""
    hits = [m for m in (_LINK_OR_BECH32_RE.search(text), _BASE58_RE.search(text)) if m]
    if not hits:
        return None
    found = min(hits, key=lambda m: m.start()).group(0)
    return found if len(found) <= 24 else found[:14] + "…" + found[-6:]


def _in(cp: int, ranges) -> bool:
    return any(lo <= cp <= hi for lo, hi in ranges)


def _emojiish(cp: int | None) -> bool:
    return cp is not None and (0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF or 0x2B00 <= cp <= 0x2BFF or cp == 0xFE0F)


def _joining_script(cp: int | None) -> bool:
    return cp is not None and 0x0600 <= cp <= 0x0DFF


def _script(cp: int) -> str | None:
    for name, ranges in _SCRIPTS:
        if _in(cp, ranges):
            return name
    return None


def _u(cp: int) -> str:
    return f"U+{cp:04X}"


def text_warnings(text: str) -> list[tuple[str, str]]:
    """(code, detail) for every problem in ``text``, in the order of ``CODES``."""
    cps = [ord(c) for c in text]
    bidi: list[str] = []
    invisible: list[str] = []
    for i, cp in enumerate(cps):
        if cp in _BIDI:
            if _u(cp) not in bidi:
                bidi.append(_u(cp))
            continue
        if not _in(cp, _INVISIBLE_RANGES):
            continue
        prev = cps[i - 1] if i else None
        nxt = cps[i + 1] if i + 1 < len(cps) else None
        if cp == 0x200D and _emojiish(prev) and _emojiish(nxt):
            continue
        if cp == 0x200C and _joining_script(prev) and _joining_script(nxt):
            continue
        if _u(cp) not in invisible:
            invisible.append(_u(cp))
    out: list[tuple[str, str]] = []
    if bidi:
        out.append(("TEXT_BIDI_CONTROL", ", ".join(bidi[:5])))
    if invisible:
        out.append(("TEXT_INVISIBLE_CHAR", ", ".join(invisible[:5])))
    mixed = _mixed_script_word(text)
    if mixed:
        out.append(("TEXT_MIXED_SCRIPT", mixed))
    found = _embedded_address(text)
    if found:
        out.append(("TEXT_EMBEDDED_ADDRESS", found))
    return out


def _mixed_script_word(text: str) -> str | None:
    """The first word that mixes Latin, Cyrillic and Greek letters, with its scripts."""
    word: list[str] = []
    scripts: list[str] = []

    def done() -> str | None:
        if len(scripts) > 1:
            return "".join(word) + " (" + "+".join(scripts) + ")"
        return None

    for ch in text + " ":
        cp = ord(ch)
        s = _script(cp)
        if s is not None or (word and _COMBINING[0] <= cp <= _COMBINING[1]):
            word.append(ch)
            if s is not None and s not in scripts:
                scripts.append(s)
            continue
        hit = done()
        if hit:
            return hit
        word, scripts = [], []
    return None


@dataclass(frozen=True)
class TextIssue:
    payment: int  # position in the request, from 1
    paramindex: int
    field: str  # memo | label | message
    code: str
    detail: str

    @property
    def param(self) -> str:
        return self.field + ("" if self.paramindex == 0 else f".{self.paramindex}")

    def to_json(self) -> dict:
        return {"payment": self.payment, "paramindex": self.paramindex, "field": self.field, "param": self.param,
                "code": self.code, "detail": self.detail}


def memo_text(memo: bytes | None) -> str | None:
    """The memo as text, or None if it is absent or not UTF-8 (a binary memo is not shown as text)."""
    if memo is None:
        return None
    try:
        return memo.decode("utf-8")
    except UnicodeDecodeError:
        return None


def text_safety_issues(req: PaymentRequest) -> list[TextIssue]:
    """Every text warning in a parsed request: payments in order, then memo, label, message."""
    out: list[TextIssue] = []
    for n, p in enumerate(req.payments, 1):
        for name, text in (("memo", memo_text(p.memo)), ("label", p.label), ("message", p.message)):
            if text is None:
                continue
            for code, detail in text_warnings(text):
                out.append(TextIssue(n, p.index, name, code, detail))
            if name == "label" and len(text) > LABEL_MAX:
                out.append(TextIssue(n, p.index, name, "LABEL_TOO_LONG", f"{len(text)} > {LABEL_MAX}"))
    return out
