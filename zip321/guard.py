"""Pre-payment policy guard: ALLOW or DENY a ZIP 321 request before a wallet or an agent pays it.

An AI agent (or any automated payer) reads untrusted text: invoices, web pages, emails. Any of it
can carry a ``zcash:`` link that pays the wrong address, adds a second recipient, de-shields, or
puts the owner's seed phrase in the memo. ``check`` reads the link with the strict parser of this
kit and applies an owner's policy (JSON, see ``Policy.from_dict``). It fails closed: a link that
does not parse, a policy or state file that cannot be read, or any unexpected error gives DENY.

What is checked (each a reason code, see docs/GUARD.md):

* the link itself: strict ZIP 321 + address checks (``INVALID_URI``), the policy's network
  (``WRONG_NETWORK``), ``req-asset`` (``ASSET_NOT_ALLOWED``), a missing amount (``AMOUNT_MISSING``);
* who is paid: allowlist **by receiver** (a Unified Address matches when every receiver it has
  belongs to one allowlisted payee, so the payee's own Orchard-only UA matches; a UA that mixes a
  payee's receiver with a foreign one is ``RECEIVER_SMUGGLING``), ``NOT_ALLOWLISTED``, and
  ``LOOKALIKE`` when an unknown address shares its first or last characters with a payee's;
* which pool: the receiver a wallet will use (Orchard, then Sapling, then transparent);
  transparent and TEX are ``DESHIELDING`` unless the policy allows it for that payee;
* how many and how much: ``TOO_MANY_RECIPIENTS``, ``DUPLICATE_PAYEE`` (one payee twice in a
  request, a split around the per-payment cap), ``OVER_PAYMENT_LIMIT``, ``OVER_REQUEST_LIMIT``,
  ``OVER_DAILY_LIMIT`` and ``VELOCITY`` (rolling 24 hours, kept in a state file);
* the text: ``MEMO_SEED_PHRASE`` (a run of BIP 39 English words, also split by punctuation,
  digits or invisible characters, with Cyrillic/Greek look-alike letters folded, or wrapped in
  base64 / hex), ``MEMO_KEY_MATERIAL`` (spending and viewing keys, extended private keys, WIF),
  ``MEMO_BINARY``, owner patterns (``MEMO_PATTERN``), and the text warnings of
  ``textsafety`` (an address inside the memo/label/message, bidi controls, invisible characters,
  mixed-script words) as reasons to deny;
* ``REPLAY``: the same request, or the same memo to the same payee, already allowed within the
  replay window.

Warnings (never a reason to deny) also carry wallet behavior from ``zip321/wallets.py``: a
multi-payment link that Zodl Android 3.19.0-3.21.2 reviews as one payment but pays in full
(``WALLET_HIDDEN_PAYMENT``), wallets that read only payment 1 or refuse it, an address given only
as a parameter, and a memo that is not one line of printable ASCII.

What is NOT checked: the transaction a wallet builds from the request. This guard sees the
request, not the PCZT; see docs/GUARD.md for what that leaves open.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from pathlib import Path

from .address import SAPLING_HRPS, TC_ORCHARD, TC_P2PKH, TC_P2SH, TC_SAPLING, TEX_HRPS, UA_HRPS, decode_address
from .address import encode_sapling, encode_transparent
from .address import _read_compactsize  # same decoder as the address check
from .encoding import base58check_decode, bech32_decode
from .errors import Zip321Error
from .f4jumble import f4jumble_inv
from .textsafety import _BIDI, _INVISIBLE_RANGES, _in, memo_text, text_warnings
from .uri import build, parse, parse_amount
from .wallets import wallet_notes

ALLOW, DENY = "ALLOW", "DENY"
POOLS = ("orchard", "sapling", "transparent")
DAY = 24 * 3600
DENY_TEXT_DEFAULT = ("TEXT_EMBEDDED_ADDRESS", "TEXT_BIDI_CONTROL", "TEXT_INVISIBLE_CHAR", "TEXT_MIXED_SCRIPT")

REASONS = {
    "INVALID_URI": "the link is not a valid ZIP 321 request",
    "WRONG_NETWORK": "an address is for another network than the policy's",
    "ASSET_NOT_ALLOWED": "the request is for a custom asset (req-asset), not ZEC",
    "AMOUNT_MISSING": "no amount: an agent must not choose one",
    "NOT_ALLOWLISTED": "the recipient is not on the allowlist",
    "LOOKALIKE": "the recipient is not allowlisted but looks like an allowlisted payee",
    "RECEIVER_SMUGGLING": "a Unified Address mixes a payee's receiver with a foreign one",
    "DESHIELDING": "the payment would leave the shielded pools (transparent or TEX recipient)",
    "POOL_NOT_ALLOWED": "the payment would land in a pool the policy does not allow",
    "TOO_MANY_RECIPIENTS": "the request pays more recipients than the policy allows",
    "DUPLICATE_PAYEE": "one payee appears twice in the request (a split around the per-payment limit)",
    "OVER_PAYMENT_LIMIT": "the amount is over the per-payment limit",
    "OVER_REQUEST_LIMIT": "the request total is over the per-request limit",
    "OVER_DAILY_LIMIT": "this payment would take the last 24 hours over the daily limit",
    "VELOCITY": "too many payments in the last 24 hours",
    "MEMO_SEED_PHRASE": "the memo contains a run of BIP 39 seed words",
    "MEMO_KEY_MATERIAL": "the memo contains a spending key, viewing key or private key",
    "MEMO_BINARY": "the memo is binary and cannot be inspected",
    "MEMO_PATTERN": "the memo matches a pattern the owner denied",
    "TEXT_EMBEDDED_ADDRESS": "the memo, label or message carries an address or a zcash: link",
    "TEXT_BIDI_CONTROL": "the memo, label or message has a bidirectional control character",
    "TEXT_INVISIBLE_CHAR": "the memo, label or message has an invisible character",
    "TEXT_MIXED_SCRIPT": "a word mixes Latin, Cyrillic or Greek letters",
    "REPLAY": "this request (or this memo to this payee) was already allowed within the replay window",
    "POLICY_ERROR": "the policy cannot be used",
    "STATE_ERROR": "the state file cannot be read or written",
    "GUARD_ERROR": "unexpected error in the guard",
}
WARNINGS = {
    "UA_TRANSPARENT_RECEIVER": "the Unified Address also has a transparent receiver; a wallet without shielded support could use it",
    "IGNORED_PARAM": "an unknown optional parameter is ignored",
    "LABEL_TOO_LONG": "the label is long enough to push the address off a small screen",
    "MEMO_HEX_SECRET": "the memo holds 64 hex characters (the size of a private key, or a transaction id)",
    # wallet behavior (zip321/wallets.py, appliedzcash.com, CC0): not ZIP rules, what real wallets do with the link
    "WALLET_HIDDEN_PAYMENT": "some wallet versions show only payment 1 for review but send every payment: confirm the total",
    "WALLET_MULTI_PAYMENT": "several wallets read only payment 1, refuse the link, or leave the recipient empty",
    "WALLET_ADDRESS_PARAM": "no address after 'zcash:': some wallets ignore the address parameter or refuse the link",
    "WALLET_MEMO_BYTES": "the memo is not one line of printable ASCII; some wallets change such bytes",
}


class PolicyError(ValueError):
    """The policy file is unusable; the guard denies everything with it."""


# ---------------------------------------------------------------- receivers


def receivers(address: str) -> frozenset[tuple[str, bytes]]:
    """The receivers a payment to ``address`` can reach, as (kind, raw bytes).

    A Unified Address gives each of its receivers; a TEX address is the P2PKH receiver it wraps
    (ZIP 320). Unknown UA items are kept with their typecode, so they never match a payee.
    """
    info = decode_address(address)
    if info.kind in ("p2pkh", "p2sh"):
        return frozenset({(info.kind, base58check_decode(address)[2:])})
    hrp, payload, _ = bech32_decode(address)
    if info.kind == "sapling":
        return frozenset({("sapling", payload)})
    if info.kind == "tex":
        return frozenset({("p2pkh", payload)})
    raw = f4jumble_inv(payload)[:-16]
    out = set()
    pos = 0
    names = {TC_P2PKH: "p2pkh", TC_P2SH: "p2sh", TC_SAPLING: "sapling", TC_ORCHARD: "orchard"}
    while pos < len(raw):
        tc, pos = _read_compactsize(raw, pos)
        ln, pos = _read_compactsize(raw, pos)
        value = raw[pos : pos + ln]
        pos += ln
        if 0xC0 <= tc <= 0xFC:
            continue  # metadata
        out.add((names.get(tc, f"unknown-0x{tc:X}"), value))
    return frozenset(out)


def pool_of(address: str) -> str:
    """The pool a wallet pays: Orchard if the address has it, then Sapling, else transparent."""
    info = decode_address(address)
    if info.kind == "unified":
        if "orchard" in info.receivers:
            return "orchard"
        if "sapling" in info.receivers:
            return "sapling"
        return "transparent"
    return "sapling" if info.kind == "sapling" else "transparent"


_BECH32_HRPS = frozenset((*UA_HRPS, *TEX_HRPS, *SAPLING_HRPS))


def _visible_parts(address: str) -> tuple[str, str]:
    """(prefix a person reads as the kind, the rest): 'utest1' + data, or 'tm' + base58 body."""
    low = address.lower()
    if "1" in low and low.rsplit("1", 1)[0] in _BECH32_HRPS:
        hrp, data = low.rsplit("1", 1)
        return hrp + "1", data
    return address[:2], address[2:]


def lookalike(candidate: str, known: str) -> tuple[int, int]:
    """(shared leading, shared trailing) characters after the visible prefix; (0, 0) if the prefixes differ."""
    p1, d1 = _visible_parts(candidate)
    p2, d2 = _visible_parts(known)
    if p1 != p2 or d1 == d2:
        return 0, 0
    lead = 0
    while lead < min(len(d1), len(d2)) and d1[lead] == d2[lead]:
        lead += 1
    trail = 0
    while trail < min(len(d1), len(d2)) - lead and d1[-1 - trail] == d2[-1 - trail]:
        trail += 1
    return lead, trail


# ---------------------------------------------------------------- memo scanning


@lru_cache(maxsize=1)
def bip39_words() -> frozenset[str]:
    text = resources.files("zip321").joinpath("_vendor/bip39_english.txt").read_text(encoding="ascii")
    words = frozenset(text.split())
    assert len(words) == 2048
    return words


# Cyrillic and Greek letters that look like Latin ones; folded only inside a word that also has Latin letters
_CONFUSABLE = str.maketrans({
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t",
    "у": "y", "х": "x", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "һ": "h", "ӏ": "l", "ԛ": "q", "ԝ": "w",
    "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "χ": "x",
})
_WORD_RE = re.compile(r"[^\W\d_]+")
_B64_RE = re.compile(r"^[A-Za-z0-9+/_-]{24,}={0,2}$")
_HEX_RE = re.compile(r"^(?:[0-9a-fA-F]{2}){12,}$")
_KEY_RE = re.compile(
    r"secret-extended-key-(?:main|test|regtest)1|(?:uview|uivk)(?:test|regtest)?1[02-9ac-hj-np-z]{20,}"
    r"|zx(?:view|views|viewtestsapling)[a-z]*1[02-9ac-hj-np-z]{20,}|zivk[a-z]*1[02-9ac-hj-np-z]{20,}"
    r"|(?<![0-9A-Za-z])[xt]prv[1-9A-HJ-NP-Za-km-z]{100,}"
    r"|(?<![0-9A-Za-z])[5KLc9][1-9A-HJ-NP-Za-km-z]{50,51}(?![0-9A-Za-z])",
    re.I | re.ASCII,
)
_HEX64_RE = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")


def _clean(text: str) -> str:
    """Invisible and bidi characters become spaces (a zero-width space must not glue or hide words)."""
    text = "".join(" " if (ord(c) in _BIDI or _in(ord(c), _INVISIBLE_RANGES)) else c for c in text)
    return unicodedata.normalize("NFKC", text)


def _words(text: str) -> list[str]:
    out = []
    for w in _WORD_RE.findall(_clean(text)):
        w = w.lower()
        if any("a" <= c <= "z" for c in w):
            w = w.translate(_CONFUSABLE)
        out.append(w)
    return out


def seed_run(text: str) -> int:
    """The longest run of consecutive BIP 39 English words in ``text`` (separators: anything not a letter)."""
    words = bip39_words()
    best = run = 0
    for w in _words(text):
        run = run + 1 if w in words else 0
        best = max(best, run)
    return best


def _unwrapped(text: str) -> list[str]:
    """``text`` and, if it is one base64 or hex blob, its decoded text (one level)."""
    out = [text]
    t = text.strip()
    candidates = []
    if _HEX_RE.match(t):
        candidates.append(bytes.fromhex(t))
    if _B64_RE.match(t):
        import base64
        import binascii

        s = t.rstrip("=")
        for alt in (s.replace("-", "+").replace("_", "/"),):
            try:
                candidates.append(base64.b64decode(alt + "=" * (-len(alt) % 4), validate=True))
            except (binascii.Error, ValueError):
                pass
    for raw in candidates:
        try:
            out.append(raw.decode("utf-8"))
        except UnicodeDecodeError:
            pass
    return out


def memo_secret(text: str, seed_words: int = 12) -> str | None:
    """What secret ``text`` carries, in words ("12 BIP 39 seed words in a row", "a spending key ..."), or None.

    The same scan as the guard's MEMO_SEED_PHRASE and MEMO_KEY_MATERIAL, offline, for any caller.
    """
    for t in _unwrapped(text):
        run = seed_run(t)
        if run >= seed_words:
            return f"{run} BIP 39 seed words in a row" + ("" if t is text else " (after decoding base64/hex)")
    for t in _unwrapped(text):
        m = _KEY_RE.search(_clean(t))
        if m:
            return f"a spending, viewing or private key ({m.group(0)[:16]}...)"
    return None


def looks_like(candidate: str, saved, prefix: int = 4, suffix: int = 4) -> tuple[str, int, int] | None:
    """(saved address, shared leading, shared trailing) for the saved address ``candidate`` imitates best, or None.

    ``candidate`` is a different address that starts or ends like one of ``saved`` (address poisoning:
    a person checks the first and last characters). An address equal to a saved one is not a lookalike.
    A saved Unified Address is also compared through its Sapling and transparent receivers written alone.
    """
    try:
        cand_recv = receivers(candidate)
    except Zip321Error:
        return None
    best = None
    for known in saved:
        try:
            info = decode_address(known)
            recv = receivers(known)
        except Zip321Error:
            continue
        if cand_recv == recv:
            return None
        for spelling in _spellings(known, recv, info.network):
            lead, trail = lookalike(candidate, spelling)
            if (lead >= prefix or trail >= suffix) and (best is None or lead + trail > best[1] + best[2]):
                best = (known, lead, trail)
    return best


# ---------------------------------------------------------------- policy


@dataclass(frozen=True)
class Payee:
    name: str
    address: str
    receivers: frozenset
    allow_transparent: bool = False
    max_per_payment: int | None = None
    spellings: tuple[str, ...] = ()  # the address and its Sapling / transparent receivers written on their own


def _spellings(address: str, recv: frozenset, network: str) -> tuple[str, ...]:
    out = [address]
    for kind, raw in sorted(recv):
        if kind == "sapling":
            out.append(encode_sapling(network, raw))
        elif kind in ("p2pkh", "p2sh"):
            out.append(encode_transparent(kind, network, raw))
    return tuple(dict.fromkeys(out))


def _zat(value, where: str) -> int:
    if not isinstance(value, str):
        raise PolicyError(f"{where}: amounts are strings in ZEC, e.g. \"0.01\" (JSON numbers are not exact)")
    try:
        return parse_amount(value, where)
    except Zip321Error as exc:
        raise PolicyError(f"{where}: {exc.code}") from None


def _keys(d: dict, allowed: set[str], where: str) -> None:
    if not isinstance(d, dict):
        raise PolicyError(f"{where} must be an object")
    extra = set(d) - allowed
    if extra:
        raise PolicyError(f"{where}: unknown key(s) {sorted(extra)} (a typo would silently weaken the policy)")


@dataclass
class Policy:
    network: str
    payees: list[Payee]
    max_per_payment: int
    max_per_day: int
    max_per_request: int | None = None
    max_payments_per_day: int | None = None
    max_recipients: int = 1
    allowed_pools: tuple[str, ...] = ("orchard", "sapling")
    lookalike_prefix: int = 4
    lookalike_suffix: int = 4
    seed_words: int = 12
    allow_binary_memo: bool = False
    deny_text: tuple[str, ...] = DENY_TEXT_DEFAULT
    deny_patterns: tuple[re.Pattern, ...] = ()
    replay_window: int = DAY
    state_file: str | None = None

    @classmethod
    def from_dict(cls, d: dict, base: Path | None = None) -> "Policy":
        _keys(d, {"network", "payees", "limits", "allowed_pools", "lookalike", "memo", "replay_window_hours",
                  "state_file", "comment"}, "policy")
        network = d.get("network")
        if network not in ("main", "test", "regtest"):
            raise PolicyError("policy.network must be \"main\", \"test\" or \"regtest\"")
        payees = []
        seen: dict = {}
        for i, p in enumerate(d.get("payees") or []):
            where = f"payees[{i}]"
            _keys(p, {"name", "address", "allow_transparent", "max_per_payment", "comment"}, where)
            if not isinstance(p.get("name"), str) or not p["name"].strip():
                raise PolicyError(f"{where}.name is required")
            try:
                info = decode_address(p.get("address") or "")
                recv = receivers(p["address"])
            except Zip321Error as exc:
                raise PolicyError(f"{where}.address: {exc.code}") from None
            if info.network != network:
                raise PolicyError(f"{where}.address is a {info.network} address, the policy is {network}")
            for r in recv:
                if r in seen and seen[r] != p["name"]:
                    raise PolicyError(f"{where}: shares a receiver with payee {seen[r]!r}")
                seen[r] = p["name"]
            payees.append(Payee(p["name"], p["address"], recv, bool(p.get("allow_transparent", False)),
                                None if p.get("max_per_payment") is None else _zat(p["max_per_payment"], f"{where}.max_per_payment"),
                                _spellings(p["address"], recv, network)))
        if not payees:
            raise PolicyError("policy.payees is empty: nothing could ever be paid")
        limits = d.get("limits")
        _keys(limits, {"max_per_payment", "max_per_day", "max_per_request", "max_payments_per_day", "max_recipients"}, "limits")
        for k in ("max_per_payment", "max_per_day"):
            if k not in limits:
                raise PolicyError(f"limits.{k} is required")
        mr = limits.get("max_recipients", 1)
        mp = limits.get("max_payments_per_day")
        if not isinstance(mr, int) or isinstance(mr, bool) or mr < 1:
            raise PolicyError("limits.max_recipients must be a whole number >= 1")
        if mp is not None and (not isinstance(mp, int) or isinstance(mp, bool) or mp < 1):
            raise PolicyError("limits.max_payments_per_day must be a whole number >= 1")
        pools = tuple(d.get("allowed_pools", ("orchard", "sapling")))
        if not pools or any(x not in POOLS for x in pools):
            raise PolicyError(f"allowed_pools: choose from {list(POOLS)}")
        look = d.get("lookalike", {})
        _keys(look, {"prefix", "suffix"}, "lookalike")
        memo = d.get("memo", {})
        _keys(memo, {"seed_words", "allow_binary", "deny_text", "deny_patterns"}, "memo")
        seed_words = memo.get("seed_words", 12)
        if not isinstance(seed_words, int) or not 3 <= seed_words <= 24:
            raise PolicyError("memo.seed_words must be between 3 and 24")
        deny_text = tuple(memo.get("deny_text", DENY_TEXT_DEFAULT))
        if any(c not in DENY_TEXT_DEFAULT for c in deny_text):
            raise PolicyError(f"memo.deny_text: choose from {list(DENY_TEXT_DEFAULT)}")
        try:
            patterns = tuple(re.compile(p, re.I) for p in memo.get("deny_patterns", []))
        except (re.error, TypeError) as exc:
            raise PolicyError(f"memo.deny_patterns: {exc}") from None
        hours = d.get("replay_window_hours", 24)
        if not isinstance(hours, (int, float)) or isinstance(hours, bool) or not 0 <= hours <= 24 * 365:
            raise PolicyError("replay_window_hours must be a number of hours")
        state = d.get("state_file")
        if state is not None:
            state = str((base or Path.cwd()) / state) if not Path(state).is_absolute() else state
        return cls(
            network=network, payees=payees,
            max_per_payment=_zat(limits["max_per_payment"], "limits.max_per_payment"),
            max_per_day=_zat(limits["max_per_day"], "limits.max_per_day"),
            max_per_request=None if limits.get("max_per_request") is None else _zat(limits["max_per_request"], "limits.max_per_request"),
            max_payments_per_day=mp, max_recipients=mr, allowed_pools=pools,
            lookalike_prefix=int(look.get("prefix", 4)), lookalike_suffix=int(look.get("suffix", 4)),
            seed_words=seed_words, allow_binary_memo=bool(memo.get("allow_binary", False)),
            deny_text=deny_text, deny_patterns=patterns, replay_window=int(hours * 3600), state_file=state,
        )

    @classmethod
    def load(cls, path: str | os.PathLike) -> "Policy":
        p = Path(path)
        try:
            d = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise PolicyError(f"cannot read {p}: {exc}") from None
        return cls.from_dict(d, p.resolve().parent)


# ---------------------------------------------------------------- verdict


@dataclass
class Finding:
    code: str
    payment: int | None = None  # position in the request, from 1
    detail: str = ""

    @property
    def message(self) -> str:
        return REASONS.get(self.code) or WARNINGS.get(self.code, self.code)

    def to_json(self) -> dict:
        return {"code": self.code, "payment": self.payment, "message": self.message, "detail": self.detail}

    def line(self) -> str:
        where = f"payment {self.payment}: " if self.payment else ""
        return f"{self.code}  {where}{self.message}" + (f" ({self.detail})" if self.detail else "")


@dataclass
class Verdict:
    verdict: str
    reasons: list[Finding] = field(default_factory=list)
    warnings: list[Finding] = field(default_factory=list)
    payments: list[dict] = field(default_factory=list)
    canonical_uri: str | None = None
    recorded: bool = False

    @property
    def allowed(self) -> bool:
        return self.verdict == ALLOW

    @property
    def codes(self) -> list[str]:
        return [r.code for r in self.reasons]

    def to_json(self) -> dict:
        return {
            "verdict": self.verdict,
            "reasons": [r.to_json() for r in self.reasons],
            "warnings": [w.to_json() for w in self.warnings],
            "payments": self.payments,
            "canonical_uri": self.canonical_uri,
            "recorded": self.recorded,
        }

    def format(self) -> str:
        lines = [self.verdict]
        lines += ["  deny: " + r.line() for r in self.reasons]
        lines += ["  warn: " + w.line() for w in self.warnings]
        for p in self.payments:
            lines.append(f"  payment {p['payment']}: {p['amount'] or '?'} ZEC to {p['payee'] or 'unknown recipient'} ({p['pool']})")
        if self.allowed and self.canonical_uri:
            lines.append(f"  pay exactly: {self.canonical_uri}")
        return "\n".join(lines)


def _zec(zat: int) -> str:
    """ZEC amount of any size (a sum of several payments can exceed the 21M cap of format_amount)."""
    whole, frac = divmod(zat, 100_000_000)
    frac_s = f"{frac:08d}".rstrip("0")
    return f"{whole}.{frac_s}" if frac_s else str(whole)


def _deny(code: str, detail: str = "") -> Verdict:
    return Verdict(DENY, [Finding(code, None, detail)])


# ---------------------------------------------------------------- state


class State:
    """Allowed spends and seen requests in the last window; a JSON file, or memory when ``path`` is None.

    Only hashes are stored for requests and memos, never their text.
    """

    def __init__(self, path: str | None = None):
        self.path = path
        self.spends: list[dict] = []  # {"t": epoch seconds, "zat": int, "payee": name}
        self.seen: list[dict] = []  # {"t": epoch seconds, "h": sha256 hex}
        if path and Path(path).exists():
            d = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(d, dict) or d.get("version") != 1:
                raise ValueError("unknown state file format")
            self.spends = [dict(t=float(s["t"]), zat=int(s["zat"]), payee=str(s["payee"])) for s in d["spends"]]
            self.seen = [dict(t=float(s["t"]), h=str(s["h"])) for s in d["seen"]]

    def prune(self, now: float, keep: int) -> None:
        self.spends = [s for s in self.spends if now - s["t"] < DAY]
        self.seen = [s for s in self.seen if now - s["t"] < keep]

    def save(self) -> None:
        if not self.path:
            return
        data = json.dumps({"version": 1, "spends": self.spends, "seen": self.seen}, indent=1)
        folder = Path(self.path).resolve().parent
        folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".guard-state-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, self.path)


def _h(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- the guard


class Guard:
    def __init__(self, policy: Policy, state_path: str | None = None, clock=time.time):
        self.policy = policy
        self.state_path = state_path if state_path is not None else policy.state_file
        self.clock = clock
        self._memory = State(None) if not self.state_path else None

    def check(self, uri: str, record: bool = True) -> Verdict:
        """ALLOW or DENY ``uri``; on ALLOW with ``record`` the spend and the request are remembered."""
        try:
            return self._check(uri, record)
        except Exception as exc:  # fail closed, whatever happens
            return _deny("GUARD_ERROR", f"{type(exc).__name__}: {exc}")

    def _state(self) -> State:
        return self._memory if self._memory is not None else State(self.state_path)

    def _check(self, uri: str, record: bool) -> Verdict:
        pol = self.policy
        if not isinstance(uri, str):
            return _deny("INVALID_URI", "not a string")
        uri = uri.strip()
        try:
            req = parse(uri, network=pol.network)
        except Zip321Error as exc:
            code = "WRONG_NETWORK" if exc.code in ("NETWORK_MISMATCH", "MIXED_NETWORKS") else "INVALID_URI"
            return _deny(code, exc.code + (f" in '{exc.param}'" if exc.param else "") + (f": {exc.detail}" if exc.detail else ""))
        try:
            state = self._state()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return _deny("STATE_ERROR", f"{type(exc).__name__}: {exc}")
        now = self.clock()
        state.prune(now, max(pol.replay_window, DAY))

        v = Verdict(DENY)
        deny, warn = v.reasons, v.warnings
        if len(req.payments) > pol.max_recipients:
            deny.append(Finding("TOO_MANY_RECIPIENTS", None, f"{len(req.payments)} recipients, the policy allows {pol.max_recipients}"))

        per_payee: dict[str, int] = {}
        payee_of: list[Payee | None] = []
        for n, p in enumerate(req.payments, 1):
            payee = self._match(n, p.address, deny)
            payee_of.append(payee)
            pool = pool_of(p.address)
            v.payments.append({"payment": n, "address": p.address, "payee": payee.name if payee else None,
                               "amount": p.amount_zec, "amount_zat": p.amount_zat, "pool": pool})
            if pool == "transparent":
                if not ("transparent" in pol.allowed_pools and payee and payee.allow_transparent):
                    kind = p.info.kind
                    deny.append(Finding("DESHIELDING", n, f"{kind} recipient: amount and address are public on-chain"
                                        + ("; ZIP 320: only from transparent funds" if kind == "tex" else "")))
            elif pool not in pol.allowed_pools:
                deny.append(Finding("POOL_NOT_ALLOWED", n, f"{pool}; allowed: {', '.join(pol.allowed_pools)}"))
            if p.info.kind == "unified" and any(r in ("p2pkh", "p2sh") for r in p.info.receivers):
                warn.append(Finding("UA_TRANSPARENT_RECEIVER", n))
            if p.asset is not None:
                deny.append(Finding("ASSET_NOT_ALLOWED", n))
            elif p.amount_zat is None:
                deny.append(Finding("AMOUNT_MISSING", n))
            else:
                cap = min(pol.max_per_payment, payee.max_per_payment if payee and payee.max_per_payment is not None else pol.max_per_payment)
                if p.amount_zat > cap:
                    deny.append(Finding("OVER_PAYMENT_LIMIT", n, f"{p.amount_zec} ZEC > {_zec(cap)} ZEC"))
            if payee:
                if payee.name in per_payee:
                    deny.append(Finding("DUPLICATE_PAYEE", n, f"{payee.name!r} is also payment {per_payee[payee.name]}"))
                else:
                    per_payee[payee.name] = n
            for k in p.other:
                warn.append(Finding("IGNORED_PARAM", n, k))
            self._text(n, p, deny, warn)

        for w in wallet_notes(req, uri):
            m = re.fullmatch(r"memo\.?(\d*)", w.param or "")
            pos = None if not m else next(i for i, p in enumerate(req.payments, 1) if p.index == int(m.group(1) or 0))
            warn.append(Finding(w.code, pos, w.detail))

        total = req.total_zat
        if pol.max_per_request is not None and total > pol.max_per_request:
            deny.append(Finding("OVER_REQUEST_LIMIT", None, f"{_zec(total)} ZEC > {_zec(pol.max_per_request)} ZEC"))
        spent = sum(s["zat"] for s in state.spends)
        if spent + total > pol.max_per_day:
            deny.append(Finding("OVER_DAILY_LIMIT", None, f"{_zec(spent)} ZEC already in 24 h + {_zec(total)} ZEC > {_zec(pol.max_per_day)} ZEC"))
        if pol.max_payments_per_day is not None and len(state.spends) + len(req.payments) > pol.max_payments_per_day:
            deny.append(Finding("VELOCITY", None, f"{len(state.spends)} payments in 24 h, limit {pol.max_payments_per_day}"))

        canonical = build(req.payments, network=pol.network)
        hashes = [_h("uri", canonical)]
        for p, payee in zip(req.payments, payee_of):
            if p.memo and payee:
                hashes.append(_h("memo", payee.name, p.memo.hex()))
        recent = {s["h"] for s in state.seen if now - s["t"] < pol.replay_window}
        if any(h in recent for h in hashes):
            deny.append(Finding("REPLAY", None, f"within {pol.replay_window // 3600} h"))

        v.canonical_uri = canonical
        if deny:
            return v
        v.verdict = ALLOW
        if record:
            for p, payee in zip(req.payments, payee_of):
                state.spends.append({"t": now, "zat": p.amount_zat or 0, "payee": payee.name})
            state.seen += [{"t": now, "h": h} for h in hashes]
            try:
                state.save()
            except OSError as exc:
                return _deny("STATE_ERROR", f"cannot record the payment: {exc}")
            v.recorded = True
        return v

    def _match(self, n: int, address: str, deny: list[Finding]) -> Payee | None:
        recv = receivers(address)
        for payee in self.policy.payees:
            if recv <= payee.receivers:
                return payee
        for payee in self.policy.payees:
            shared = recv & payee.receivers
            if shared:
                foreign = sorted(k for k, _ in recv - payee.receivers)
                deny.append(Finding("RECEIVER_SMUGGLING", n, f"has {payee.name!r}'s {', '.join(sorted(k for k, _ in shared))} "
                                    f"receiver and a foreign {', '.join(foreign)} receiver"))
                return None
        deny.append(Finding("NOT_ALLOWLISTED", n, address[:12] + "..." + address[-6:]))
        best = None
        for payee in self.policy.payees:
            for known in payee.spellings:
                lead, trail = lookalike(address, known)
                if lead >= self.policy.lookalike_prefix or trail >= self.policy.lookalike_suffix:
                    if best is None or lead + trail > best[1] + best[2]:
                        best = (payee, lead, trail)
        if best:
            payee, lead, trail = best
            prefix = _visible_parts(address)[0]
            same = [f"first {lead} characters after '{prefix}'" if lead else "", f"last {trail} characters" if trail else ""]
            deny.append(Finding("LOOKALIKE", n, f"looks like {payee.name!r}: same {' and '.join(x for x in same if x)}, different address"))
        return None

    def _text(self, n: int, p, deny: list[Finding], warn: list[Finding]) -> None:
        pol = self.policy
        if p.memo is not None:
            text = memo_text(p.memo)
            if text is None:
                if not pol.allow_binary_memo:
                    deny.append(Finding("MEMO_BINARY", n, f"{len(p.memo)} bytes, first byte 0x{p.memo[0]:02x}"))
            else:
                for t in _unwrapped(text):
                    run = seed_run(t)
                    if run >= pol.seed_words:
                        deny.append(Finding("MEMO_SEED_PHRASE", n, f"{run} BIP 39 words in a row" + ("" if t is text else ", after decoding base64/hex")))
                        break
                for t in _unwrapped(text):
                    m = _KEY_RE.search(_clean(t))
                    if m:
                        deny.append(Finding("MEMO_KEY_MATERIAL", n, m.group(0)[:16] + "..."))
                        break
                if _HEX64_RE.search(text):
                    warn.append(Finding("MEMO_HEX_SECRET", n))
                for rx in pol.deny_patterns:
                    if rx.search(text):
                        deny.append(Finding("MEMO_PATTERN", n, rx.pattern))
                        break
        for name, text in (("memo", memo_text(p.memo)), ("label", p.label), ("message", p.message)):
            if text is None:
                continue
            for code, detail in text_warnings(text):
                if code in pol.deny_text:
                    deny.append(Finding(code, n, f"{name}: {detail}"))
            if name == "label" and len(text) > 64:
                warn.append(Finding("LABEL_TOO_LONG", n, f"{len(text)} characters"))


def check(uri: str, policy: Policy | dict | str | os.PathLike, *, state_path: str | None = None,
          record: bool = False, clock=time.time) -> Verdict:
    """One-shot check. ``policy`` is a Policy, a dict or a path; an unusable policy gives DENY POLICY_ERROR."""
    try:
        if isinstance(policy, Policy):
            pol = policy
        elif isinstance(policy, dict):
            pol = Policy.from_dict(policy)
        else:
            pol = Policy.load(policy)
    except PolicyError as exc:
        return _deny("POLICY_ERROR", str(exc))
    except Exception as exc:
        return _deny("POLICY_ERROR", f"{type(exc).__name__}: {exc}")
    return Guard(pol, state_path, clock).check(uri, record=record)


__all__ = ["ALLOW", "DENY", "Finding", "Guard", "Policy", "PolicyError", "REASONS", "State", "Verdict", "WARNINGS",
           "bip39_words", "check", "lookalike", "looks_like", "memo_secret", "pool_of", "receivers", "seed_run"]
