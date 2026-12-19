"""ZIP 321 payment request URIs: strict parser and builder.

Implements https://zips.z.cash/zip-0321 . Decisions where the ZIP leaves room
are documented in README.md ("Interpretation notes") and are mirrored exactly
by web/zip321.js.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .address import AddressInfo, decode_address, guess_kind
from .encoding import EncodingError, b64url_decode, b64url_encode
from .errors import Zip321Error

ZAT_PER_ZEC = 100_000_000
MAX_ZAT = 21_000_000 * ZAT_PER_ZEC
MEMO_MAX = 512
ASSET_V0_LEN = 1 + 8 + 66

KNOWN = ("address", "amount", "memo", "label", "message", "req-asset")

_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+\-]*)(?:\.([0-9]*))?$")
_AMOUNT_RE = re.compile(r"^([0-9]+)(?:\.([0-9]+))?$")
_UNRESERVED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_QCHAR = _UNRESERVED | set("!$'()*+,;:@")
_HEX = set("0123456789abcdefABCDEF")


@dataclass(frozen=True)
class Asset:
    version: int
    value: int  # minimal units
    asset_id: bytes

    def to_json(self) -> dict:
        return {"version": self.version, "value": str(self.value), "asset_id_hex": self.asset_id.hex()}


@dataclass
class Payment:
    address: str
    amount_zat: int | None = None
    memo: bytes | None = None
    label: str | None = None
    message: str | None = None
    asset: Asset | None = None
    other: dict[str, str | None] = field(default_factory=dict)
    index: int = 0
    info: AddressInfo | None = None

    @property
    def amount_zec(self) -> str | None:
        return None if self.amount_zat is None else format_amount(self.amount_zat)

    def to_json(self) -> dict:
        d = {
            "index": self.index,
            "address": self.address,
            "amount_zat": None if self.amount_zat is None else str(self.amount_zat),
            "memo_hex": None if self.memo is None else self.memo.hex(),
            "label": self.label,
            "message": self.message,
            "asset": None if self.asset is None else self.asset.to_json(),
        }
        if self.other:
            d["other_params"] = dict(self.other)
        if self.info is not None:
            d["address_info"] = self.info.to_json()
        return d


@dataclass
class PaymentRequest:
    payments: list[Payment]

    @property
    def network(self) -> str | None:
        nets = {p.info.network for p in self.payments if p.info}
        return nets.pop() if len(nets) == 1 else None

    @property
    def total_zat(self) -> int:
        return sum(p.amount_zat or 0 for p in self.payments)

    def to_json(self) -> dict:
        return {"ok": True, "payments": [p.to_json() for p in self.payments]}


# ---------------------------------------------------------------- amounts


def parse_amount(s: str, param: str = "amount") -> int:
    """Parse a ZIP 321 decimal ZEC amount into zatoshis (strict)."""
    if "%" in s:
        raise Zip321Error("PERCENT_NOT_ALLOWED", "percent-encoding inside an amount", param)
    m = _AMOUNT_RE.match(s)
    if not m:
        raise Zip321Error("INVALID_AMOUNT", f"{s!r} is not digits[.digits]", param)
    whole, frac = m.group(1), m.group(2) or ""
    if len(frac) > 8:
        raise Zip321Error("AMOUNT_TOO_MANY_DECIMALS", f"{len(frac)} decimals", param)
    zat = int(whole) * ZAT_PER_ZEC + int(frac.ljust(8, "0") or "0")
    if zat > MAX_ZAT:
        raise Zip321Error("AMOUNT_TOO_LARGE", s, param)
    return zat


def format_amount(zat: int) -> str:
    if not 0 <= zat <= MAX_ZAT:
        raise Zip321Error("AMOUNT_TOO_LARGE" if zat > MAX_ZAT else "INVALID_AMOUNT", str(zat))
    whole, frac = divmod(zat, ZAT_PER_ZEC)
    frac_s = f"{frac:08d}".rstrip("0")
    return f"{whole}.{frac_s}" if frac_s else str(whole)


# ---------------------------------------------------------------- memo / asset


def decode_memo(s: str, param: str = "memo") -> bytes:
    if "%" in s:
        raise Zip321Error("PERCENT_NOT_ALLOWED", "percent-encoding inside a memo", param)
    try:
        memo = b64url_decode(s)
    except EncodingError as exc:
        raise Zip321Error("INVALID_MEMO", str(exc), param) from None
    if len(memo) > MEMO_MAX:
        raise Zip321Error("MEMO_TOO_LONG", f"{len(memo)} bytes", param)
    return memo


def encode_memo(memo: bytes | str) -> str:
    if isinstance(memo, str):
        memo = memo.encode("utf-8")
    if len(memo) > MEMO_MAX:
        raise Zip321Error("MEMO_TOO_LONG", f"{len(memo)} bytes", "memo")
    return b64url_encode(memo)


def decode_asset(s: str, param: str = "req-asset") -> Asset:
    try:
        raw = b64url_decode(s)
    except EncodingError as exc:
        raise Zip321Error("INVALID_ASSET", str(exc), param) from None
    if not raw:
        raise Zip321Error("INVALID_ASSET", "empty value", param)
    if raw[0] != 0x00:
        raise Zip321Error("ASSET_UNSUPPORTED_VERSION", f"version byte 0x{raw[0]:02x}", param)
    if len(raw) != ASSET_V0_LEN:
        raise Zip321Error("INVALID_ASSET", f"version 0 needs {ASSET_V0_LEN} bytes, got {len(raw)}", param)
    return Asset(0, int.from_bytes(raw[1:9], "little"), raw[9:])


def encode_asset(asset: Asset) -> str:
    if asset.version != 0 or len(asset.asset_id) != 66 or not 0 <= asset.value < 2**64:
        raise Zip321Error("INVALID_ASSET", "only version 0 with a 66-byte asset id is supported")
    return b64url_encode(b"\x00" + asset.value.to_bytes(8, "little") + asset.asset_id)


# ---------------------------------------------------------------- qchar text


def _check_qchars(s: str, param: str) -> None:
    i = 0
    while i < len(s):
        c = s[i]
        if c == "%":
            if i + 3 > len(s):
                raise Zip321Error("INVALID_PERCENT_ENCODING", f"truncated escape at position {i}", param)
            if s[i + 1] not in _HEX or s[i + 2] not in _HEX:
                raise Zip321Error("INVALID_PERCENT_ENCODING", f"bad escape {s[i:i+3]!r}", param)
            i += 3
            continue
        if c not in _QCHAR:
            raise Zip321Error("INVALID_CHARACTER", f"character {c!r} is not allowed in a value", param)
        i += 1


def _pct_decode(s: str, param: str) -> str:
    _check_qchars(s, param)
    out = bytearray()
    i = 0
    while i < len(s):
        if s[i] == "%":
            out.append(int(s[i + 1 : i + 3], 16))
            i += 3
        else:
            out += s[i].encode()
            i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        raise Zip321Error("INVALID_UTF8", "", param) from None


def pct_encode(text: str) -> str:
    return "".join(c if c in _UNRESERVED else "".join(f"%{b:02X}" for b in c.encode("utf-8")) for c in text)


# ---------------------------------------------------------------- parser


def _check_address_syntax(value: str, param: str) -> None:
    if value == "":
        raise Zip321Error("EMPTY_ADDRESS", "", param)
    if "%" in value:
        raise Zip321Error("PERCENT_NOT_ALLOWED", "percent-encoding inside an address", param)
    if not (value.isascii() and value.isalnum()):
        bad = next(c for c in value if not (c.isascii() and c.isalnum()))
        raise Zip321Error("ADDRESS_SYNTAX", f"character {bad!r}", param)


def parse(uri: str, *, network: str | None = None, check_addresses: bool = True) -> PaymentRequest:
    """Parse and fully validate a ZIP 321 URI.

    ``network`` ("main", "test" or "regtest"), if given, is the network the
    wallet runs on; addresses for another network are rejected.
    ``check_addresses=False`` validates only the URI grammar and semantics
    (useful for the ZIP's own examples, which contain placeholder addresses).
    """
    if not isinstance(uri, str):
        raise TypeError("uri must be str")
    if uri[:6].lower() != "zcash:":
        raise Zip321Error("NOT_ZCASH_URI")
    rest = uri[6:]
    if rest.startswith("//"):
        raise Zip321Error("AUTHORITY_NOT_ALLOWED")
    for c in rest:
        if c in " \t\r\n#" or ord(c) < 0x21 or ord(c) > 0x7E:
            raise Zip321Error("INVALID_CHARACTER", f"character {c!r} cannot appear in a ZIP 321 URI")
    path, qmark, query = rest.partition("?")
    if not path and not qmark:
        raise Zip321Error("EMPTY_REQUEST")

    # (index, name) -> raw value (None = no '=')
    params: dict[tuple[int, str], str | None] = {}
    original_name: dict[tuple[int, str], str] = {}
    if path:
        _check_address_syntax(path, "address")
        params[(0, "address")] = path
        original_name[(0, "address")] = "address"

    if qmark:
        for part in query.split("&"):
            if part == "":
                continue  # the grammar allows empty zcashparam
            key, eq, value = part.partition("=")
            if "%" in key:
                raise Zip321Error("PERCENT_NOT_ALLOWED", "percent-encoding inside a parameter name", key)
            m = _KEY_RE.match(key)
            if not m:
                raise Zip321Error("INVALID_PARAM_NAME", repr(key), key)
            name, idx_s = m.group(1).lower(), m.group(2)
            if idx_s is None:
                index = 0
            elif idx_s == "" or idx_s[0] == "0" or len(idx_s) > 4:
                raise Zip321Error("INVALID_PARAM_INDEX", repr(idx_s), key)
            else:
                index = int(idx_s)
            if name in KNOWN and not eq:
                raise Zip321Error("VALUELESS_PARAM", "", key)
            slot = (index, name)
            if slot in params:
                raise Zip321Error("DUPLICATE_PARAM", "", key)
            params[slot] = value if eq else None
            original_name[slot] = key

    payments: dict[int, Payment] = {}
    pending: dict[int, list[tuple[str, str | None, str]]] = {}
    for (index, name), value in params.items():
        key = original_name[(index, name)]
        if name == "address":
            _check_address_syntax(value or "", key)
            payments[index] = Payment(address=value or "", index=index)
        else:
            pending.setdefault(index, []).append((name, value, key))

    for index, items in sorted(pending.items()):
        for name, value, key in items:
            if name == "amount":
                parse_amount(value or "", key)
            elif name == "memo":
                decode_memo(value or "", key)
            elif name == "req-asset":
                decode_asset(value or "", key)
            elif name in ("label", "message"):
                _pct_decode(value or "", key)
            else:
                if value is not None:
                    _check_qchars(value, key)
                if name.startswith("req-"):
                    raise Zip321Error("UNKNOWN_REQUIRED_PARAM", "", key)
        if index not in payments:
            raise Zip321Error("MISSING_ADDRESS", f"no address{'' if index == 0 else '.' + str(index)}", items[0][2])

    if not payments:
        raise Zip321Error("NO_PAYMENTS")

    for index, items in pending.items():
        p = payments[index]
        for name, value, key in items:
            if name == "amount":
                p.amount_zat = parse_amount(value or "", key)
            elif name == "memo":
                p.memo = decode_memo(value or "", key)
            elif name == "req-asset":
                p.asset = decode_asset(value or "", key)
            elif name == "label":
                p.label = _pct_decode(value or "", key)
            elif name == "message":
                p.message = _pct_decode(value or "", key)
            else:
                p.other[key] = None if value is None else _pct_decode(value, key)

    ordered = [payments[i] for i in sorted(payments)]
    nets = set()
    for p in ordered:
        addr_param = "address" if p.index == 0 else f"address.{p.index}"
        if check_addresses:
            try:
                p.info = decode_address(p.address)
            except Zip321Error as exc:
                raise Zip321Error(exc.code, exc.detail, addr_param) from None
            kind = p.info.kind
            memo_ok = p.info.can_receive_memo
            orchard = p.info.has_orchard
            nets.add(p.info.network)
            if network and p.info.network != network:
                raise Zip321Error("NETWORK_MISMATCH", f"{p.info.network} address, expected {network}", addr_param)
        else:
            kind = guess_kind(p.address)
            memo_ok = kind not in ("p2pkh", "p2sh", "tex")
            orchard = kind in (None, "unified")
        suffix = "" if p.index == 0 else f".{p.index}"
        if p.memo is not None and not memo_ok:
            raise Zip321Error("MEMO_ON_TRANSPARENT", f"{kind} address cannot receive a memo", "memo" + suffix)
        if p.asset is not None:
            if p.amount_zat is not None:
                raise Zip321Error("AMOUNT_WITH_ASSET", "", "req-asset" + suffix)
            if not orchard:
                raise Zip321Error("ASSET_REQUIRES_ORCHARD", f"{kind} address", "req-asset" + suffix)
    if len(nets) > 1:
        raise Zip321Error("MIXED_NETWORKS", ", ".join(sorted(nets)))
    return PaymentRequest(ordered)


def validate(uri: str, **kw) -> Zip321Error | None:
    """Return ``None`` if ``uri`` is valid, else the error."""
    try:
        parse(uri, **kw)
    except Zip321Error as exc:
        return exc
    return None


# ---------------------------------------------------------------- builder


def build(payments: list[Payment] | Payment, *, network: str | None = None, check_addresses: bool = True) -> str:
    """Build a ZIP 321 URI and verify it by parsing it back.

    A single payment puts the address in the URI path; several payments use
    ``address``, ``address.1``, ``address.2``... in list order (a payment's
    own ``index`` is ignored).
    """
    if isinstance(payments, Payment):
        payments = [payments]
    if not payments:
        raise Zip321Error("NO_PAYMENTS")
    parts: list[str] = []
    path = ""
    single = len(payments) == 1
    for i, p in enumerate(payments):
        sfx = "" if i == 0 else f".{i}"
        _check_address_syntax(p.address, "address" + sfx)
        if single:
            path = p.address
        else:
            parts.append(f"address{sfx}={p.address}")
        if p.amount_zat is not None:
            parts.append(f"amount{sfx}={format_amount(p.amount_zat)}")
        if p.asset is not None:
            parts.append(f"req-asset{sfx}={encode_asset(p.asset)}")
        if p.memo is not None:
            parts.append(f"memo{sfx}={encode_memo(p.memo)}")
        if p.label is not None:
            parts.append(f"label{sfx}={pct_encode(p.label)}")
        if p.message is not None:
            parts.append(f"message{sfx}={pct_encode(p.message)}")
        for k, v in p.other.items():
            # parse() keeps the key as written ("foo.2"); the builder numbers payments itself
            m = _KEY_RE.match(k)
            if m and m.group(2) and m.group(2)[0] != "0" and len(m.group(2)) <= 4:
                k = m.group(1)
            if not _KEY_RE.match(k) or "." in k or k.lower() in KNOWN or k.lower().startswith("req-"):
                raise Zip321Error("INVALID_PARAM_NAME", "extra parameters must be plain unknown names", k)
            parts.append(f"{k}{sfx}" + ("" if v is None else "=" + pct_encode(v)))
    uri = "zcash:" + path + ("?" + "&".join(parts) if parts else "")
    parse(uri, network=network, check_addresses=check_addresses)
    return uri
