"""Find Zcash secrets and privacy leaks in logs, repositories and support messages.

``python -m zip321 scan PATH... | -`` reads files, directories (recursively; ``.git`` and binary
files skipped) or stdin (exit 2 if a path does not exist), and reports, never printing the secret itself:

* **secret** (exit 1): a BIP 39 seed phrase (12 or more English words in a row, also across
  lines and punctuation), a Sapling extended or raw spending key (``secret-extended-key-*``,
  ``secret-spending-key-*``), a BIP 32 extended private key (``xprv``/``tprv``), a transparent
  private key in WIF (Base58Check, prefix 0x80/0xEF, checksum verified), a Sprout spending key
  (``SK``/``ST``, checksum verified), and a seed phrase hidden in a payment link's memo;
* **viewing key** (exit 1): a Unified, Sapling or incoming viewing key (``uview``, ``uivk``,
  ``zxviews``, ``zxviewtestsapling``, ``zivks``): anyone holding it reads the wallet's history;
* **exposure** (exit 0, or 1 with ``--strict``): a ``zcash:`` payment link (with what it reveals:
  ``python -m zip321 privacy LINK``) or a Zcash address, each of which ties the log to a payer or
  a payee. Addresses and links are validated, so random strings that merely look alike are ignored.

``python -m zip321 privacy LINK`` says, for one payment link, what anyone who sees the link learns
and what the chain shows after it is paid.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from .address import decode_address
from .encoding import EncodingError, base58check_decode, bech32_decode
from .errors import Zip321Error
from .guard import _CONFUSABLE, bip39_words, seed_run
from .uri import parse
from .wallets import ATTRIBUTION, SOURCE, wallet_notes

SEED_WORDS = 12
MAX_FILE = 5 * 1024 * 1024
SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", ".tox", ".mypy_cache"}

_BECH = "02-9ac-hj-np-z"
_KEY_HRPS = (
    ("secret", "Sapling extended spending key", r"secret-extended-key-(?:main|test|regtest)"),
    ("secret", "Sapling spending key", r"secret-spending-key-(?:main|test|regtest)"),
    ("viewing key", "Unified full viewing key", r"uview(?:test|regtest)?"),
    ("viewing key", "Unified incoming viewing key", r"uivk(?:test|regtest)?"),
    ("viewing key", "Sapling extended full viewing key", r"zxviews|zxviewtestsapling|zxviewregtestsapling"),
    ("viewing key", "Sapling incoming viewing key", r"zivks|zivktestsapling|zivkregtestsapling"),
)
_KEY_RE = re.compile("|".join(f"(?P<k{i}>(?<![a-z0-9-])(?:{p})1[{_BECH}]{{20,}})" for i, (_, _, p) in enumerate(_KEY_HRPS)), re.I)
_XPRV_RE = re.compile(r"(?<![0-9A-Za-z])[xt]prv[1-9A-HJ-NP-Za-km-z]{100,112}(?![0-9A-Za-z])")
_B58_RE = re.compile(r"(?<![0-9A-Za-z])[1-9A-HJ-NP-Za-km-z]{50,53}(?![0-9A-Za-z])")
_LINK_RE = re.compile(r"zcash:[^\s\"'<>`)\]]*", re.I)
_ADDR_RE = re.compile(
    r"(?<![0-9A-Za-z])(?:t[13m2][1-9A-HJ-NP-Za-km-z]{33}"
    rf"|(?:zs|ztestsapling|zregtestsapling|u|utest|uregtest|zu|zutest|tu|tutest|tex|textest)1[{_BECH}]{{38,}})(?![0-9A-Za-z])",
    re.I,
)
_WORD_RE = re.compile(r"[^\W\d_]+")


@dataclass(frozen=True)
class Finding:
    source: str
    line: int
    severity: str  # secret | viewing key | exposure
    kind: str
    detail: str

    def format(self) -> str:
        return f"{self.source}:{self.line}: {self.severity.upper()}: {self.kind}: {self.detail}"


def _redact(s: str) -> str:
    return f"{s[:6]}… ({len(s)} characters)"


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _seed_runs(text: str, n: int):
    """(start offset, length) of every run of at least ``n`` BIP 39 words in a row."""
    words = bip39_words()
    start = count = 0
    for m in _WORD_RE.finditer(text):
        w = m.group().lower()
        if any("a" <= c <= "z" for c in w):
            w = w.translate(_CONFUSABLE)
        if w in words:
            if count == 0:
                start = m.start()
            count += 1
        else:
            if count >= n:
                yield start, count
            count = 0
    if count >= n:
        yield start, count


def explain_link(uri: str) -> list[str]:
    """What a payment link reveals: to anyone who sees it, and on chain once it is paid. Raises Zip321Error."""
    req = parse(uri)
    out = ["The whole link is readable by anyone who sees it or its QR code: chat logs, screenshots, server logs."]
    for p in req.payments:
        who = f"payment {p.index}" if len(req.payments) > 1 else "the payment"
        info = p.info or decode_address(p.address)
        seen = []
        if p.amount_zat is not None:
            seen.append(f"amount {p.amount_zec} ZEC")
        if p.memo is not None:
            seen.append(f"memo ({len(p.memo)} bytes, in plain text in the link)")
        if p.label:
            seen.append("label")
        if p.message:
            seen.append("message")
        out.append(f"{who}: the link shows the address" + (", " + ", ".join(seen) if seen else "") + ".")
        if info.kind in ("p2pkh", "p2sh"):
            out.append(f"{who}: transparent address: once paid, the address, the amount and the sender's "
                       "transparent inputs are public on chain, and every payment to it can be linked.")
        elif info.kind == "tex":
            out.append(f"{who}: TEX address (ZIP 320): the payer must pay from transparent funds, so the amount, "
                       "the address and the payer's transparent inputs are public on chain.")
        elif info.kind == "unified" and ("p2pkh" in info.receivers or "p2sh" in info.receivers):
            out.append(f"{who}: Unified Address with a transparent receiver: a wallet that cannot pay a shielded "
                       "receiver may pay the transparent one, which is public on chain; the receivers inside "
                       "the address can be read by anyone who has the link.")
        else:
            out.append(f"{who}: shielded address ({info.kind}): once paid, the chain does not show the address, "
                       "the amount or the memo; only the link itself reveals them.")
        if p.memo is not None and info.kind in ("sapling", "unified"):
            out.append(f"{who}: the memo is encrypted on chain but readable in the link.")
    if len(req.payments) > 1:
        out.append("Several payments in one link: whoever sees it learns that these recipients are paid together.")
    for w in wallet_notes(req, uri):
        out.append(f"Wallet behavior ({w.code}): {w.detail}. Source: {SOURCE}, {ATTRIBUTION}.")
    out.append("Advice: a fresh address per customer or invoice, no names or order details in label or memo, "
               "and do not log full payment links.")
    return out


def scan_text(text: str, source: str = "-", seed_words: int = SEED_WORDS) -> list[Finding]:
    found: list[Finding] = []
    for start, count in _seed_runs(text, seed_words):
        found.append(Finding(source, _line_of(text, start), "secret", "seed phrase",
                             f"{count} BIP 39 words in a row"))
    for m in _KEY_RE.finditer(text):
        i = int(m.lastgroup[1:])
        severity, kind, _ = _KEY_HRPS[i]
        s = m.group()
        try:
            bech32_decode(s)
            check = "checksum valid"
        except EncodingError:
            check = "checksum invalid or truncated"
        found.append(Finding(source, _line_of(text, m.start()), severity, kind, f"{_redact(s)}, {check}"))
    for m in _XPRV_RE.finditer(text):
        found.append(Finding(source, _line_of(text, m.start()), "secret", "BIP 32 extended private key", _redact(m.group())))
    for m in _B58_RE.finditer(text):
        s = m.group()
        try:
            body = base58check_decode(s)
        except EncodingError:
            continue
        if body[:1] in (b"\x80", b"\xef") and len(body) in (33, 34):
            found.append(Finding(source, _line_of(text, m.start()), "secret", "transparent private key (WIF)",
                                 f"{_redact(s)}, {'mainnet' if body[0] == 0x80 else 'testnet'}, checksum valid"))
        elif body[:2] in (b"\xab\x36", b"\xac\x08") and len(body) == 34:
            found.append(Finding(source, _line_of(text, m.start()), "secret", "Sprout spending key", f"{_redact(s)}, checksum valid"))
    link_spans = []
    for m in _LINK_RE.finditer(text):
        uri = m.group().rstrip(".,;:")
        link_spans.append((m.start(), m.start() + len(uri)))
        try:
            req = parse(uri)
        except Zip321Error:
            continue
        line = _line_of(text, m.start())
        for p in req.payments:
            if p.memo is not None:
                try:
                    memo = p.memo.decode("utf-8")
                except UnicodeDecodeError:
                    continue
                run = seed_run(memo)
                if run >= seed_words:
                    found.append(Finding(source, line, "secret", "seed phrase in a payment link's memo",
                                         f"{run} BIP 39 words in a row, after decoding the memo"))
        parts = [f"{len(req.payments)} payment(s)"]
        if any(p.memo is not None for p in req.payments):
            parts.append("memo readable")
        if any(p.label or p.message for p in req.payments):
            parts.append("label/message")
        if any(p.info and p.info.is_transparent_only for p in req.payments):
            parts.append("transparent recipient")
        found.append(Finding(source, line, "exposure", "payment link",
                             ", ".join(parts) + "; see `python -m zip321 privacy`"))
    for m in _ADDR_RE.finditer(text):
        if any(a <= m.start() < b for a, b in link_spans):
            continue
        try:
            info = decode_address(m.group())
        except Zip321Error:
            continue
        found.append(Finding(source, _line_of(text, m.start()), "exposure", f"{info.kind} address ({info.network})",
                             _redact(m.group())))
    found.sort(key=lambda f: (f.line, f.severity != "secret", f.kind))
    return found


def _files(path: Path):
    if not path.exists():
        raise FileNotFoundError(str(path))
    if path.is_file():
        yield path
        return
    for p in sorted(path.rglob("*")):
        if p.is_file() and not (set(p.relative_to(path).parts[:-1]) & SKIP_DIRS):
            yield p


def scan_paths(paths: list[str], stdin_text: str | None = None, seed_words: int = SEED_WORDS) -> list[Finding]:
    found: list[Finding] = []
    for arg in paths:
        if arg == "-":
            found += scan_text(stdin_text or "", "<stdin>", seed_words)
            continue
        for f in _files(Path(arg)):
            try:
                if f.stat().st_size > MAX_FILE:
                    continue
                raw = f.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw[:8192]:
                continue
            found += scan_text(raw.decode("utf-8", errors="replace"), str(f), seed_words)
    return found


def exit_code(found: list[Finding], strict: bool = False) -> int:
    if any(f.severity in ("secret", "viewing key") for f in found):
        return 1
    return 1 if strict and found else 0


def to_json(found: list[Finding]) -> str:
    return json.dumps([asdict(f) for f in found], ensure_ascii=False, indent=2)


__all__ = ["Finding", "explain_link", "exit_code", "scan_paths", "scan_text", "to_json"]
