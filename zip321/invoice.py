"""Compare a ZIP 321 payment request with a trusted invoice.

A payment link (or the QR code it was scanned from) can be swapped on the way to
the payer. The swap can keep the total and still steal: it adds a recipient, or
moves part of the amount to another one. This module compares the link with an
invoice the payer got through a separate, trusted channel and reports every
difference, payment by payment.

Invoice JSON (amounts are strings, never JSON numbers: 0.1 is not exact in binary)::

    {
      "network": "test",
      "payments": [
        {"address": "utest1...", "amount": "1.25", "memo": "Order 42", "label": "Coffee shop"},
        {"address": "tmEZ...",   "amount": "0.05"}
      ]
    }

``network`` may also be given per payment. ``memo`` is UTF-8 text; ``memo_hex``
gives raw bytes instead. ``memo`` and ``label`` are compared only when the
invoice gives them. A bare list of payments is accepted as the whole invoice.

Address equality is byte equality of the decoded address: the upper-case form
of a Bech32 address that QR codes use equals its lower-case form, and nothing
else is equal. In particular a Unified Address is NOT treated as equal to one of
its own receivers, or to another Unified Address that shares a receiver: anyone
can build a Unified Address from a merchant's receiver plus their own Orchard
receiver, and a wallet pays the receiver it prefers. Such pairs are reported as
``ADDRESS_DIFFERS`` with a ``SHARES_RECEIVER`` note that names the shared receiver.

Two checks look at the link alone, with the invoice and the payer's saved addresses as the trusted
side: ``LOOKALIKE_ADDRESS`` (a different address that starts or ends like an invoice or saved
address: address poisoning) and ``MEMO_SECRET`` (a memo that carries a seed phrase or a key).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from pathlib import Path

from .address import RECEIVER_LEN, TYPECODE_NAMES, _read_compactsize, decode_address
from .encoding import base58check_decode, bech32_decode
from .errors import Zip321Error
from .f4jumble import f4jumble_inv
from .lint import LANGS
from .lint import explain as explain_error
from .lint import warning_text
from .textsafety import TextIssue, text_safety_issues
from .uri import Payment, format_amount, parse, parse_amount

NETWORKS = ("main", "test", "regtest")
NETWORK_NAMES = {"main": "mainnet", "test": "testnet", "regtest": "regtest"}
OK_CODES = frozenset({"ALL_MATCH", "MATCH"})
# notes explain the finding right before them; they never appear alone
NOTE_CODES = frozenset({"SHARES_RECEIVER", "AMOUNT_DECIMAL_SHIFT"})
# differences in who is paid how much (as opposed to memo or label)
MONEY_CODES = frozenset(
    {"ADDRESS_DIFFERS", "AMOUNT_DIFFERS", "AMOUNT_MISSING", "ASSET_INSTEAD", "MISSING_RECIPIENT", "EXTRA_RECIPIENT", "NETWORK_DIFFERS"}
)
NONE = "—"


class InvoiceError(ValueError):
    """The invoice itself is unusable (bad JSON, bad address, float amount ...)."""


# ---------------------------------------------------------------- addresses


def address_identity(addr: str) -> tuple:
    """What makes two addresses the same: the decoded bytes, not the spelling."""
    if "1" in addr:
        try:
            hrp, payload, _ = bech32_decode(addr)
            return ("bech32", hrp, payload)
        except ValueError:
            pass
    return ("base58", base58check_decode(addr))


def address_receivers(addr: str) -> dict[str, bytes]:
    """Receiver name -> raw bytes. A TEX address is a P2PKH key hash (ZIP 320)."""
    info = decode_address(addr)
    if info.kind in ("p2pkh", "p2sh"):
        return {info.kind: base58check_decode(addr)[2:]}
    _, payload, _ = bech32_decode(addr)
    if info.kind == "sapling":
        return {"sapling": payload}
    if info.kind == "tex":
        return {"p2pkh": payload}
    raw = f4jumble_inv(payload)[:-16]
    out: dict[str, bytes] = {}
    pos = 0
    while pos < len(raw):
        tc, pos = _read_compactsize(raw, pos)
        ln, pos = _read_compactsize(raw, pos)
        if tc in RECEIVER_LEN:
            out[TYPECODE_NAMES[tc]] = raw[pos : pos + ln]
        pos += ln
    return out


def shared_receivers(a: str, b: str) -> list[str]:
    ra, rb = address_receivers(a), address_receivers(b)
    return [name for name in ("p2pkh", "p2sh", "sapling", "orchard") if name in ra and ra[name] == rb.get(name)]


# ---------------------------------------------------------------- invoice


@dataclass
class InvoiceLine:
    line: int  # 1-based
    address: str
    amount_zat: int | None
    memo: bytes | None
    memo_given: bool
    label: str | None
    network: str
    identity: tuple = ()


def _memo_text(m: bytes | None) -> str:
    if m is None:
        return NONE
    try:
        return json.dumps(m.decode("utf-8"), ensure_ascii=False)
    except UnicodeDecodeError:
        return "0x" + m.hex()


def load_invoice(data) -> list[InvoiceLine]:
    """Validate an invoice (dict, list, JSON text or a path) and return its lines."""
    if isinstance(data, Path):
        data = data.read_text(encoding="utf-8-sig")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError as exc:
            raise InvoiceError(f"the invoice is not valid JSON: {exc}") from None
    if isinstance(data, list):
        data = {"payments": data}
    if not isinstance(data, dict) or not isinstance(data.get("payments"), list) or not data["payments"]:
        raise InvoiceError('the invoice must be an object with a non-empty "payments" list')
    top_net = data.get("network")
    if top_net is not None and top_net not in NETWORKS:
        raise InvoiceError(f'"network" must be one of {", ".join(NETWORKS)}')
    lines: list[InvoiceLine] = []
    for i, p in enumerate(data["payments"], 1):
        where = f"payment {i}"
        if not isinstance(p, dict) or not isinstance(p.get("address"), str):
            raise InvoiceError(f'{where}: needs an "address" string')
        unknown = set(p) - {"address", "amount", "memo", "memo_hex", "label", "network"}
        if unknown:
            raise InvoiceError(f"{where}: unknown field(s) {', '.join(sorted(unknown))}")
        try:
            info = decode_address(p["address"])
        except Zip321Error as exc:
            raise InvoiceError(f"{where}: {exc.code}: {exc.explanation}") from None
        net = p.get("network", top_net)
        if net is not None and net not in NETWORKS:
            raise InvoiceError(f'{where}: "network" must be one of {", ".join(NETWORKS)}')
        if net is not None and net != info.network:
            raise InvoiceError(f"{where}: the address is for {info.network}, the invoice says {net}")
        amount = p.get("amount")
        if amount is not None:
            if not isinstance(amount, str):
                raise InvoiceError(f'{where}: write the amount as a string, e.g. "0.1" (JSON numbers are not exact)')
            try:
                amount = parse_amount(amount)
            except Zip321Error as exc:
                raise InvoiceError(f"{where}: amount {p['amount']!r}: {exc.explanation}") from None
        if "memo" in p and "memo_hex" in p:
            raise InvoiceError(f'{where}: give "memo" or "memo_hex", not both')
        memo = None
        if "memo" in p:
            if not isinstance(p["memo"], str):
                raise InvoiceError(f'{where}: "memo" must be text')
            memo = p["memo"].encode("utf-8")
        elif "memo_hex" in p:
            if not isinstance(p["memo_hex"], str) or not re.fullmatch(r"(?:[0-9a-fA-F]{2})*", p["memo_hex"]):
                raise InvoiceError(f'{where}: "memo_hex" is not hex')
            memo = bytes.fromhex(p["memo_hex"])
        if memo is not None and len(memo) > 512:
            raise InvoiceError(f"{where}: the memo is longer than 512 bytes")
        label = p.get("label")
        if label is not None and not isinstance(label, str):
            raise InvoiceError(f'{where}: "label" must be text')
        lines.append(
            InvoiceLine(i, p["address"], amount, memo, "memo" in p or "memo_hex" in p, label, info.network, address_identity(p["address"]))
        )
    nets = {ln.network for ln in lines}
    if len(nets) > 1:
        raise InvoiceError("the invoice mixes networks; one payment request cannot pay both")
    return lines


# ---------------------------------------------------------------- report


@dataclass
class Finding:
    code: str
    line: int | None = None  # invoice line (1-based)
    payment: int | None = None  # position of the payment in the link (1-based)
    values: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.code in OK_CODES

    def message(self, lang: str = "en") -> str:
        extra = {} if self.line is None else {"line": str(self.line)}
        return render(self.code, {**self.values, **extra}, lang)

    def to_json(self, lang: str = "en") -> dict:
        return {
            "code": self.code,
            "ok": self.ok,
            "line": self.line,
            "payment": self.payment,
            "values": dict(self.values),
            "message": self.message(lang),
        }


@dataclass
class Row:
    """One row of the side-by-side table: an invoice line and the link payment paired with it."""

    line: int | None
    payment: int | None
    expected_address: str | None
    expected_amount: str | None
    actual_address: str | None
    actual_amount: str | None
    status: str  # match | differs | missing | extra

    def to_json(self) -> dict:
        return dict(self.__dict__)


@dataclass
class InvoiceReport:
    findings: list[Finding]
    rows: list[Row]
    warnings: list[TextIssue] = field(default_factory=list)  # text safety (memo, label, message); do not change ok

    @property
    def ok(self) -> bool:
        return all(f.ok for f in self.findings)

    @property
    def codes(self) -> list[str]:
        return [f.code for f in self.findings]

    def to_json(self, lang: str = "en") -> dict:
        return {
            "ok": self.ok,
            "findings": [f.to_json(lang) for f in self.findings],
            "rows": [r.to_json() for r in self.rows],
            "warnings": [{**w.to_json(), "message": warning_text(w.code, lang)} for w in self.warnings],
        }


def short(addr: str) -> str:
    return addr if len(addr) <= 22 else addr[:12] + "…" + addr[-6:]


@lru_cache(maxsize=1)
def invoice_messages() -> dict[str, dict[str, str]]:
    """code -> {lang: template}; copied from web/i18n.js by tools/sync_messages.py."""
    return json.loads(resources.files("zip321").joinpath("messages.json").read_text(encoding="utf-8"))["invoice"]


# findings of the link alone; the web page does not raise them, so their text lives here
LINK_MESSAGES = {
    "LOOKALIKE_ADDRESS": {
        "en": "Payment {payment}: {got_full} looks like your saved address {known_full} (same {same}) but is a different address. "
              "This is address poisoning: do not pay it.",
        "ru": "Платёж {payment}: {got_full} похож на ваш сохранённый адрес {known_full} (совпадают {same}), но это другой адрес. "
              "Это подмена адреса (address poisoning): не платите.",
        "kk": "{payment}-төлем: {got_full} сіздің сақталған {known_full} мекенжайыңызға ұқсайды ({same} бірдей), бірақ бұл басқа мекенжай. "
              "Бұл мекенжайды алмастыру (address poisoning): төлемеңіз.",
    },
    "MEMO_SECRET": {
        "en": "Payment {payment}: the memo carries {what}. Whoever reads the memo can take the wallet's funds: do not pay this link.",
        "ru": "Платёж {payment}: в мемо {what}. Кто прочитает мемо, заберёт средства кошелька: не платите по этой ссылке.",
        "kk": "{payment}-төлем: мемода {what} бар. Мемоны оқыған адам әмияндағы қаражатты алады: бұл сілтеме бойынша төлемеңіз.",
    },
}
_SAME = {
    "en": ("first {lead} characters after '{prefix}'", "last {trail} characters", " and "),
    "ru": ("первые {lead} символов после '{prefix}'", "последние {trail} символов", " и "),
    "kk": ("'{prefix}' кейінгі алғашқы {lead} таңба", "соңғы {trail} таңба", " және "),
}


def render(code: str, values: dict[str, str], lang: str = "en") -> str:
    msgs = {**invoice_messages(), **LINK_MESSAGES}
    tr = msgs[code + "_LESS"] if code == "AMOUNT_DECIMAL_SHIFT" and values.get("dir") == "less" else msgs[code]
    text = tr.get(lang) or tr["en"]
    vals = dict(values)
    for k in ("addr", "exp_addr", "got_addr"):
        if k in vals:
            vals[k] = short(vals[k])
    if code == "LINK_INVALID":
        vals["reason"] = explain_error(values["error"], lang)
    if code == "LOOKALIKE_ADDRESS":
        first, last, join = _SAME.get(lang, _SAME["en"])
        parts = [first.format(**values) if values["lead"] != "0" else "", last.format(**values) if values["trail"] != "0" else ""]
        vals["same"] = join.join(x for x in parts if x)
    if code == "NETWORK_DIFFERS":
        vals["exp"], vals["got"] = NETWORK_NAMES[vals["exp"]], NETWORK_NAMES[vals["got"]]
    for k, v in vals.items():
        text = text.replace("{" + k + "}", v)
    return text


# ---------------------------------------------------------------- comparison


def _amt(zat: int | None) -> str:
    return NONE if zat is None else format_amount(zat)


def decimal_shift(expected: int, got: int) -> tuple[int, str] | None:
    """(factor, "more"|"less") when ``got`` is ``expected`` with the decimal point moved, e.g. 0.012 for 0.0012.

    The factor is a power of ten of at least 10. Equal or zero amounts and any
    other ratio give ``None``.
    """
    if expected <= 0 or got <= 0 or expected == got:
        return None
    big, small = max(expected, got), min(expected, got)
    if big % small:
        return None
    q = big // small
    factor = q
    while q % 10 == 0:
        q //= 10
    if q != 1:
        return None
    return factor, ("more" if got > expected else "less")


def check_invoice(uri: str, invoice, known: list[str] | tuple[str, ...] = ()) -> InvoiceReport:
    """Compare ``uri`` with ``invoice`` (anything :func:`load_invoice` accepts, or its result).

    ``known`` are addresses the payer trusts besides the invoice (an address book); a link
    address that imitates one of them, or an invoice address, is reported as ``LOOKALIKE_ADDRESS``.

    Raises :class:`InvoiceError` if the invoice is unusable. An invalid link is
    not an exception: it is reported as a ``LINK_INVALID`` finding.
    """
    lines = invoice if isinstance(invoice, list) and invoice and isinstance(invoice[0], InvoiceLine) else load_invoice(invoice)
    network = lines[0].network
    try:
        req = parse(uri, check_addresses=True)
    except Zip321Error as exc:
        values = {"error": exc.code}
        if exc.param:
            values["param"] = exc.param
        return InvoiceReport([Finding("LINK_INVALID", values=values)], [])

    pays: list[Payment] = req.payments
    ids = [address_identity(p.address) for p in pays]
    findings: list[Finding] = []

    for pos, p in enumerate(pays, 1):
        if p.info.network != network:
            findings.append(Finding("NETWORK_DIFFERS", payment=pos, values={"addr": p.address, "exp": network, "got": p.info.network}))

    # pair invoice lines with link payments
    pair: dict[int, int] = {}  # invoice index -> link index
    used: set[int] = set()

    def take(pred) -> None:
        for li, ln in enumerate(lines):
            if li in pair:
                continue
            for pi, p in enumerate(pays):
                if pi not in used and pred(ln, pi, p):
                    pair[li] = pi
                    used.add(pi)
                    break

    take(lambda ln, pi, p: ids[pi] == ln.identity and p.amount_zat == ln.amount_zat)
    take(lambda ln, pi, p: ids[pi] == ln.identity)
    take(lambda ln, pi, p: bool(shared_receivers(ln.address, p.address)))
    take(lambda ln, pi, p: ln.amount_zat is not None and p.amount_zat == ln.amount_zat)

    rows: list[Row] = []
    for li, ln in enumerate(lines):
        if li not in pair:
            findings.append(Finding("MISSING_RECIPIENT", line=ln.line, values={"addr": ln.address, "exp": _amt(ln.amount_zat)}))
            rows.append(Row(ln.line, None, ln.address, _amt(ln.amount_zat), None, None, "missing"))
            continue
        pi = pair[li]
        p = pays[pi]
        pos = pi + 1
        before = len(findings)
        if ids[pi] != ln.identity:
            findings.append(Finding("ADDRESS_DIFFERS", ln.line, pos, {"exp_addr": ln.address, "got_addr": p.address}))
            shared = shared_receivers(ln.address, p.address)
            if shared:
                findings.append(Finding("SHARES_RECEIVER", ln.line, pos, {"recv": ", ".join(shared)}))
        if ln.amount_zat is not None and p.amount_zat != ln.amount_zat:
            v = {"addr": ln.address, "exp": _amt(ln.amount_zat)}
            if p.asset is not None:
                findings.append(Finding("ASSET_INSTEAD", ln.line, pos, v))
            elif p.amount_zat is None:
                findings.append(Finding("AMOUNT_MISSING", ln.line, pos, v))
            else:
                findings.append(Finding("AMOUNT_DIFFERS", ln.line, pos, {**v, "got": _amt(p.amount_zat)}))
                shift = decimal_shift(ln.amount_zat, p.amount_zat)
                if shift:
                    findings.append(
                        Finding("AMOUNT_DECIMAL_SHIFT", ln.line, pos, {"exp": v["exp"], "got": _amt(p.amount_zat), "factor": str(shift[0]), "dir": shift[1]})
                    )
        if ln.memo_given and p.memo != ln.memo:
            findings.append(Finding("MEMO_DIFFERS", ln.line, pos, {"addr": ln.address, "exp": _memo_text(ln.memo), "got": _memo_text(p.memo)}))
        if ln.label is not None and p.label != ln.label:
            got = NONE if p.label is None else json.dumps(p.label, ensure_ascii=False)
            findings.append(Finding("LABEL_DIFFERS", ln.line, pos, {"exp": json.dumps(ln.label, ensure_ascii=False), "got": got}))
        same = len(findings) == before
        if same:
            findings.append(Finding("MATCH", ln.line, pos, {"addr": ln.address, "exp": _amt(ln.amount_zat)}))
        rows.append(Row(ln.line, pos, ln.address, _amt(ln.amount_zat), p.address, _amt(p.amount_zat), "match" if same else "differs"))

    for pi, p in enumerate(pays):
        if pi not in used:
            findings.append(Finding("EXTRA_RECIPIENT", payment=pi + 1, values={"addr": p.address, "got": _amt(p.amount_zat)}))
            rows.append(Row(None, pi + 1, None, None, p.address, _amt(p.amount_zat), "extra"))

    findings += _link_alone(pays, ids, lines, known)
    differs = any(not f.ok for f in findings)
    money = any(f.code in MONEY_CODES for f in findings)
    if all(ln.amount_zat is not None for ln in lines) and all(p.amount_zat is not None for p in pays):
        exp_total = sum(ln.amount_zat for ln in lines)
        got_total = sum(p.amount_zat for p in pays)
        if exp_total != got_total:
            findings.append(Finding("TOTAL_DIFFERS", values={"exp": _amt(exp_total), "got": _amt(got_total)}))
        elif money:
            findings.append(Finding("SAME_TOTAL_DIFFERENT_SPLIT", values={"total": _amt(exp_total)}))
        elif not differs:
            findings.insert(0, Finding("ALL_MATCH", values={"n": str(len(lines)), "total": _amt(exp_total)}))
    elif not differs:
        findings.insert(0, Finding("ALL_MATCH", values={"n": str(len(lines)), "total": NONE}))
    return InvoiceReport(findings, rows, text_safety_issues(req))


def _link_alone(pays: list[Payment], ids: list[tuple], lines: list[InvoiceLine], known) -> list[Finding]:
    """LOOKALIKE_ADDRESS and MEMO_SECRET: what the link carries, whatever the invoice says."""
    from .guard import _visible_parts, looks_like, memo_secret
    from .textsafety import memo_text

    trusted = list(dict.fromkeys([ln.address for ln in lines] + list(known)))
    trusted_ids = {ln.identity for ln in lines}
    for k in known:
        try:
            trusted_ids.add(address_identity(k))
        except ValueError:
            pass
    out: list[Finding] = []
    for pos, (p, ident) in enumerate(zip(pays, ids), 1):
        if ident not in trusted_ids:
            hit = looks_like(p.address, trusted)
            if hit:
                saved, lead, trail = hit
                out.append(Finding("LOOKALIKE_ADDRESS", payment=pos, values={
                    "payment": str(pos), "got_full": p.address, "known_full": saved,
                    "lead": str(lead), "trail": str(trail), "prefix": _visible_parts(p.address)[0]}))
        text = memo_text(p.memo) if p.memo is not None else None
        what = memo_secret(text) if text else None
        if what:
            out.append(Finding("MEMO_SECRET", payment=pos, values={"payment": str(pos), "what": what}))
    return out


def format_report(report: InvoiceReport, lang: str = "en") -> str:
    head = {
        "en": ("MATCHES the invoice", "DOES NOT MATCH the invoice — do not pay"),
        "ru": ("СОВПАДАЕТ со счётом", "НЕ СОВПАДАЕТ со счётом — не платите"),
        "kk": ("шотпен СӘЙКЕС", "шотпен СӘЙКЕС ЕМЕС — төлемеңіз"),
    }[lang if lang in LANGS else "en"]
    out = [("✓ " + head[0]) if report.ok else ("✗ " + head[1])]
    for f in report.findings:
        mark = "  ✓ " if f.ok else ("    ↳ " if f.code in NOTE_CODES else "  ✗ ")
        out.append(mark + f.message(lang))
    word = {"en": "payment", "ru": "платёж", "kk": "төлем"}.get(lang, "payment")
    for w in report.warnings:
        out.append(f"  ! {word} {w.payment}, {w.param}: {warning_text(w.code, lang)} [{w.detail}]")
    return "\n".join(out)
