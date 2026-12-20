"""``zip321 lint``: every problem in a payment link, explained, with the ZIP section.

The parser stops at the first error. ``lint`` records it, sets the offending
parameter aside and parses again, so one run lists every independent problem.
Problems after the first are marked ``after_fix``: they were found once the
earlier ones were set aside.

Explanations come in English, Russian and Kazakh. The error texts are the web
page's (``web/i18n.js``), copied to ``zip321/messages.json`` by
``tools/sync_messages.py``; a test keeps the two identical.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources

from .errors import Zip321Error
from .textsafety import text_safety_issues
from .uri import PaymentRequest, parse
from .wallets import WalletNote, wallet_notes

LANGS = ("en", "ru", "kk")
ZIP321 = "https://zips.z.cash/zip-0321"

# code -> (section title in ZIP 321, anchor, normative text it rests on)
SECTIONS: dict[str, tuple[str, str, str]] = {
    "NOT_ZCASH_URI": ("URI Syntax", "uri-syntax", 'zcashurn = "zcash:" ( zcashaddress [ "?" zcashparams ] / "?" zcashparams )'),
    "AUTHORITY_NOT_ALLOWED": ("URI Syntax", "uri-syntax", 'zcashurn = "zcash:" ( zcashaddress ... ) - no "//" authority part'),
    "EMPTY_REQUEST": ("URI Syntax", "uri-syntax", 'zcashurn needs an address or "?" zcashparams after "zcash:"'),
    "INVALID_CHARACTER": ("URI Syntax", "uri-syntax", "qchar = unreserved / pct-encoded / allowed-delims / \":\" / \"@\""),
    "PERCENT_NOT_ALLOWED": ("URI Syntax", "uri-syntax", "this grammar does not allow percent encoding outside the productions that use qchar"),
    "INVALID_PERCENT_ENCODING": ("URI Syntax", "uri-syntax", 'pct-encoded = "%" HEXDIG HEXDIG (RFC 3986 section 2.1)'),
    "INVALID_UTF8": ("URI Syntax", "uri-syntax", "qchar values are percent-encoded UTF-8 (RFC 3986 section 2.5)"),
    "INVALID_PARAM_NAME": ("URI Syntax", "uri-syntax", 'paramname = ALPHA *( ALPHA / DIGIT / "+" / "-" )'),
    "INVALID_PARAM_INDEX": ("URI Semantics", "uri-semantics", 'paramindex = "." NONZERO 0*3DIGIT; a paramindex MUST NOT have leading zero(s)'),
    "VALUELESS_PARAM": ("URI Syntax", "uri-syntax", 'addrparam, amountparam, memoparam, labelparam, messageparam, assetparam all require "="'),
    "DUPLICATE_PARAM": ("URI Semantics", "uri-semantics", "There MUST NOT be more than one occurrence of a given parameter and paramindex."),
    "UNKNOWN_REQUIRED_PARAM": ("Forward compatibility", "forward-compatibility", "If a parser does not recognize any variables which are prefixed with req-, it MUST consider the entire URI invalid."),
    "MISSING_ADDRESS": ("URI Semantics", "uri-semantics", "If there are any non-address parameters having a given paramindex, then the URI MUST contain an address parameter having that paramindex."),
    "NO_PAYMENTS": ("URI Semantics", "uri-semantics", "A ZIP-321 URI represents a request for ... one or more payments."),
    "EMPTY_ADDRESS": ("URI Syntax", "uri-syntax", "zcashaddress = 1*( ALPHA / DIGIT )"),
    "ADDRESS_SYNTAX": ("URI Syntax", "uri-syntax", "zcashaddress = 1*( ALPHA / DIGIT )"),
    "INVALID_ADDRESS": ("URI Semantics", "uri-semantics", "Implementations SHOULD check that each instance of zcashaddress is a valid string encoding of an address (protocol spec section 5.6, ZIP 316)."),
    "SPROUT_NOT_ALLOWED": ("URI Semantics", "uri-semantics", "Sprout addresses MUST NOT be supported in payment requests."),
    "NETWORK_MISMATCH": ("URI Semantics", "uri-semantics", "If the context of whether the payment URI is intended for Testnet or Mainnet is available, then each address SHOULD be checked to be for the correct network."),
    "MIXED_NETWORKS": ("URI Semantics", "uri-semantics", "Implementations SHOULD construct a single transaction that pays all of the specified addresses (one transaction is on one network)."),
    "INVALID_AMOUNT": ("ZEC Transfer Amount", "zec-transfer-amount", "both the whole number and the decimal fraction MUST be nonempty. No other separators ... are permitted."),
    "AMOUNT_TOO_MANY_DECIMALS": ("ZEC Transfer Amount", "zec-transfer-amount", "There MUST NOT be more than 8 digits in the decimal fraction."),
    "AMOUNT_TOO_LARGE": ("ZEC Transfer Amount", "zec-transfer-amount", "The amount MUST NOT be greater than 21000000 ZEC."),
    "INVALID_MEMO": ("URI Syntax", "uri-syntax", "base64url ... with padding omitted. Implementations MUST NOT accept the characters +, /, and =."),
    "MEMO_TOO_LONG": ("Query Keys", "query-keys", "The decoded memo contents MUST NOT exceed 512 bytes."),
    "MEMO_ON_TRANSPARENT": ("Query Keys", "query-keys", "Parsers MUST consider the entire URI invalid if the address associated with the same paramindex does not permit the use of memos."),
    "AMOUNT_WITH_ASSET": ("URI Semantics", "uri-semantics", "A URI containing both an amount parameter and a req-asset parameter at the same paramindex MUST be rejected."),
    "INVALID_ASSET": ("Custom Assets", "custom-assets", "asset = base64url([0x00] || I2LEOSP64(value) || EncodeAssetId(AssetId))"),
    "ASSET_UNSUPPORTED_VERSION": ("Custom Assets", "custom-assets", "implementations MUST use the version value to determine how to decode the remainder of the parameter."),
    "ASSET_REQUIRES_ORCHARD": ("Custom Assets", "custom-assets", "a payment request for a Custom Asset MUST use a Unified Address that encodes at least one Orchard receiver."),
}

# Address-content errors: the rest of the link can still be checked with
# address validation switched off.
_ADDRESS_CONTENT = {"INVALID_ADDRESS", "SPROUT_NOT_ALLOWED", "NETWORK_MISMATCH", "MIXED_NETWORKS"}
# Errors after which nothing more can be said about the link.
_FATAL = {"NOT_ZCASH_URI", "AUTHORITY_NOT_ALLOWED", "EMPTY_REQUEST", "NO_PAYMENTS", "EMPTY_ADDRESS", "ADDRESS_SYNTAX"}

WARNINGS: dict[str, dict[str, str]] = {
    "MEMO_IS_PUBLIC": {
        "en": "The memo is readable by anyone who sees this link or its QR code.",
        "ru": "Мемо может прочитать любой, кто видит эту ссылку или её QR-код.",
        "kk": "Мемоны осы сілтемені немесе оның QR-кодын көрген кез келген адам оқи алады.",
    },
    "UNKNOWN_PARAM_IGNORED": {
        "en": "Wallets ignore this parameter: it is not part of ZIP 321 and has no 'req-' prefix.",
        "ru": "Кошельки проигнорируют этот параметр: его нет в ZIP 321, и у него нет префикса «req-».",
        "kk": "Әмияндар бұл параметрді елемейді: ол ZIP 321-де жоқ және «req-» префиксі жоқ.",
    },
    "ADDRESS_NOT_IN_PATH": {
        "en": "A single payment SHOULD put its address right after 'zcash:' (ZIP 321, URI Semantics).",
        "ru": "Для одного платежа адрес СЛЕДУЕТ писать сразу после «zcash:» (ZIP 321, URI Semantics).",
        "kk": "Бір төлемде мекенжайды «zcash:» дегеннен кейін бірден жазған ЖӨН (ZIP 321, URI Semantics).",
    },
    "NO_NETWORK_CHECK": {
        "en": "Addresses were not checked against a network; pass --network main or --network test.",
        "ru": "Сеть адресов не сверялась; укажите --network main или --network test.",
        "kk": "Мекенжайлардың желісі тексерілмеді; --network main немесе --network test көрсетіңіз.",
    },
}


@lru_cache(maxsize=1)
def _messages_json() -> dict:
    return json.loads(resources.files("zip321").joinpath("messages.json").read_text(encoding="utf-8"))


def messages() -> dict[str, dict[str, str]]:
    return _messages_json()["errors"]


def text_messages() -> dict[str, dict[str, str]]:
    """Text safety warnings (zip321/textsafety.py), copied from web/i18n.js."""
    return _messages_json()["text"]


def warning_text(code: str, lang: str = "en") -> str:
    tr = WARNINGS.get(code) or text_messages()[code]
    return tr.get(lang) or tr["en"]


def explain(code: str, lang: str = "en") -> str:
    tr = messages().get(code, {})
    return tr.get(lang) or tr.get("en") or code


@dataclass
class Finding:
    code: str
    param: str | None
    detail: str
    after_fix: bool = False

    @property
    def section(self) -> str:
        return SECTIONS[self.code][0]

    @property
    def url(self) -> str:
        return f"{ZIP321}#{SECTIONS[self.code][1]}"

    @property
    def rule(self) -> str:
        return SECTIONS[self.code][2]

    def to_json(self, lang: str = "en") -> dict:
        return {
            "code": self.code,
            "param": self.param,
            "detail": self.detail,
            "after_fix": self.after_fix,
            "section": f"ZIP 321, {self.section}",
            "url": self.url,
            "rule": self.rule,
            "explanation": explain(self.code, lang),
        }


@dataclass
class LintReport:
    uri: str
    errors: list[Finding] = field(default_factory=list)
    warnings: list[tuple[str, str | None, str | None]] = field(default_factory=list)  # (code, param, detail)
    request: PaymentRequest | None = None
    address_checks_off: bool = False
    wallet: list[WalletNote] = field(default_factory=list)  # wallet behavior, not ZIP rules (zip321/wallets.py)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_json(self, lang: str = "en") -> dict:
        return {
            "ok": self.ok,
            "errors": [f.to_json(lang) for f in self.errors],
            "warnings": [
                {"code": c, "param": p, "detail": d, "explanation": warning_text(c, lang)}
                for c, p, d in self.warnings
            ],
            "payments": None if self.request is None else self.request.to_json()["payments"],
            "wallet_notes": [w.to_json() for w in self.wallet],
        }


_INDEX_RE = re.compile(r"\.([0-9]+)$")


def _parts(uri: str) -> tuple[str, list[str] | None]:
    head, qmark, query = uri.partition("?")
    return head, (query.split("&") if qmark else None)


def _join(head: str, parts: list[str] | None) -> str:
    return head if parts is None else head + "?" + "&".join(parts)


def _set_aside(uri: str, err: Zip321Error) -> str | None:
    """The URI without the parameter(s) that caused ``err``, or None if that is not possible."""
    head, parts = _parts(uri)
    if parts is None or not err.param:
        return None
    key_of = [p.partition("=")[0].lower() for p in parts]
    target = err.param.lower()
    if err.code == "MISSING_ADDRESS":
        m = _INDEX_RE.search(target)
        suffix = m.group(0) if m else ""
        keep = [p for p, k in zip(parts, key_of) if (_INDEX_RE.search(k).group(0) if _INDEX_RE.search(k) else "") != suffix]
    else:
        hits = [i for i, k in enumerate(key_of) if k == target]
        if not hits:
            return None
        drop = hits[-1]  # for a duplicate, the later occurrence is the extra one
        keep = parts[:drop] + parts[drop + 1 :]
    new = _join(head, keep)
    return None if new == uri else new


def lint(uri: str, *, network: str | None = None, max_errors: int = 20) -> LintReport:
    report = LintReport(uri)
    current, check = uri, True
    while len(report.errors) < max_errors:
        try:
            req = parse(current, network=network if check else None, check_addresses=check)
        except Zip321Error as exc:
            report.errors.append(Finding(exc.code, exc.param, exc.detail, after_fix=bool(report.errors)))
            if exc.code in _FATAL:
                break
            if exc.code in _ADDRESS_CONTENT:
                if not check:
                    break
                check = False
                report.address_checks_off = True
                continue
            nxt = _set_aside(current, exc)
            if nxt is None:
                break
            current = nxt
            continue
        if not report.errors:
            report.request = req
        break
    if report.ok:
        _warnings(report, uri, network)
        report.wallet = wallet_notes(report.request, uri)
    return report


def _warnings(report: LintReport, uri: str, network: str | None) -> None:
    req = report.request
    assert req is not None
    for p in req.payments:
        suffix = "" if p.index == 0 else f".{p.index}"
        if p.memo is not None:
            report.warnings.append(("MEMO_IS_PUBLIC", "memo" + suffix, None))
        for k in p.other:
            report.warnings.append(("UNKNOWN_PARAM_IGNORED", k, None))
    for t in text_safety_issues(req):
        report.warnings.append((t.code, t.param, t.detail))
    head, _ = _parts(uri)
    if len(req.payments) == 1 and head[6:] == "":
        report.warnings.append(("ADDRESS_NOT_IN_PATH", "address", None))
    if network is None:
        report.warnings.append(("NO_NETWORK_CHECK", None, None))


_TITLE = {
    "en": ("valid ZIP 321 link", "problem(s) found", "found after setting the problems above aside", "warning",
           "rule", "the rest was checked with address validation off", "payment(s)"),
    "ru": ("ссылка соответствует ZIP 321", "проблем(ы) найдено", "найдено после того, как предыдущие проблемы отложены", "предупреждение",
           "правило", "остальное проверено без проверки адресов", "платеж(ей)"),
    "kk": ("сілтеме ZIP 321-ге сай", "мәселе табылды", "алдыңғы мәселелер шетке қойылғаннан кейін табылды", "ескерту",
           "ереже", "қалғаны мекенжай тексерусіз тексерілді", "төлем"),
}


def format_report(report: LintReport, lang: str = "en") -> str:
    t = _TITLE[lang]
    lines: list[str] = []
    if report.ok:
        n = len(report.request.payments) if report.request else 0
        lines.append(f"OK: {t[0]}, {n} {t[6]}")
    else:
        lines.append(f"{len(report.errors)} {t[1]}")
        for i, f in enumerate(report.errors, 1):
            where = f" in '{f.param}'" if f.param else ""
            lines.append(f"{i}. {f.code}{where}  [ZIP 321, {f.section}]")
            lines.append(f"   {explain(f.code, lang)}")
            lines.append(f"   {t[4]}: {f.rule}")
            lines.append(f"   {f.url}")
            if f.detail:
                lines.append(f"   detail: {f.detail}")
            if f.after_fix:
                lines.append(f"   ({t[2]})")
        if report.address_checks_off:
            lines.append(f"({t[5]})")
    for code, param, detail in report.warnings:
        where = f" ({param})" if param else ""
        tail = f" [{detail}]" if detail else ""
        lines.append(f"{t[3]}{where}: {warning_text(code, lang)}{tail}")
    for w in report.wallet:
        where = f" ({w.param})" if w.param else ""
        lines.append(f"wallet{where}: {w.code}: {w.text} [{w.detail}]")
    if report.wallet:
        lines.append("(wallet behavior from appliedzcash.com, CC0: tested Nov 2026, or source-only as marked)")
    return "\n".join(lines)
