"""Zcash address detection and validation.

Supported (Zcash Protocol Specification section 5.6, ZIP 173, ZIP 316, ZIP 320):

=========  =====================  =====================  ======================
kind       mainnet                testnet                regtest
=========  =====================  =====================  ======================
p2pkh      t1 (0x1CB8)            tm (0x1D25)            tm
p2sh       t3 (0x1CBD)            t2 (0x1CBA)            t2
sapling    zs1                    ztestsapling1          zregtestsapling1
unified    u1 / zu1 / tu1         utest1 / zutest1 / ..  uregtest1 / ...
tex        tex1                   textest1               -
sprout     zc (rejected)          zt (rejected)          -
=========  =====================  =====================  ======================

What is checked: the encoding, checksum, prefix/HRP, payload length, and for
Unified Addresses the full ZIP 316 structure (F4Jumble padding, item order,
lengths, duplicate typecodes, P2PKH+P2SH, shielded-item rules, MUST-understand
metadata). What is NOT checked: that Sapling/Orchard receiver bytes are valid
curve points (that needs Jubjub/Pallas arithmetic; full wallets do it when they
build the transaction).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .encoding import EncodingError, base58check_decode, base58check_encode, bech32_decode, bech32_encode
from .errors import Zip321Error
from .f4jumble import MAX_LEN, MIN_LEN, f4jumble, f4jumble_inv

TRANSPARENT_PREFIXES = {
    bytes([0x1C, 0xB8]): ("p2pkh", "main"),
    bytes([0x1C, 0xBD]): ("p2sh", "main"),
    bytes([0x1D, 0x25]): ("p2pkh", "test"),
    bytes([0x1C, 0xBA]): ("p2sh", "test"),
}
SPROUT_PREFIXES = {bytes([0x16, 0x9A]): "main", bytes([0x16, 0xB6]): "test"}

SAPLING_HRPS = {"zs": "main", "ztestsapling": "test", "zregtestsapling": "regtest"}
TEX_HRPS = {"tex": "main", "textest": "test"}

# HRP -> (network, revision, variant) ; variant "u" (rev 0), "zu" / "tu" (rev 2)
UA_HRPS: dict[str, tuple[str, int, str]] = {}
for _prefix, _rev in (("u", 0), ("zu", 2), ("tu", 2)):
    UA_HRPS[_prefix] = ("main", _rev, _prefix)
    UA_HRPS[_prefix + "test"] = ("test", _rev, _prefix)
    UA_HRPS[_prefix + "regtest"] = ("regtest", _rev, _prefix)

TC_P2PKH, TC_P2SH, TC_SAPLING, TC_ORCHARD = 0x00, 0x01, 0x02, 0x03
TYPECODE_NAMES = {TC_P2PKH: "p2pkh", TC_P2SH: "p2sh", TC_SAPLING: "sapling", TC_ORCHARD: "orchard"}
RECEIVER_LEN = {TC_P2PKH: 20, TC_P2SH: 20, TC_SAPLING: 43, TC_ORCHARD: 43}
TC_EXPIRY_HEIGHT, TC_EXPIRY_TIME = 0xE0, 0xE1


@dataclass(frozen=True)
class AddressInfo:
    address: str
    kind: str  # p2pkh | p2sh | sapling | unified | tex
    network: str  # main | test | regtest
    receivers: tuple[str, ...] = ()  # for unified: e.g. ("p2pkh", "sapling", "orchard")
    revision: int | None = None  # for unified
    metadata: dict = field(default_factory=dict)

    @property
    def is_transparent_only(self) -> bool:
        return not self.can_receive_memo

    @property
    def can_receive_memo(self) -> bool:
        if self.kind == "sapling":
            return True
        if self.kind == "unified":
            return "sapling" in self.receivers or "orchard" in self.receivers
        return False

    @property
    def has_orchard(self) -> bool:
        return self.kind == "unified" and "orchard" in self.receivers

    def to_json(self) -> dict:
        d = {
            "kind": self.kind,
            "network": self.network,
            "can_receive_memo": self.can_receive_memo,
        }
        if self.kind == "unified":
            d["receivers"] = list(self.receivers)
            d["revision"] = self.revision
            if self.metadata:
                d["metadata"] = dict(self.metadata)
        return d


def _bad(detail: str) -> Zip321Error:
    return Zip321Error("INVALID_ADDRESS", detail)


def _read_compactsize(buf: bytes, pos: int) -> tuple[int, int]:
    if pos >= len(buf):
        raise _bad("truncated unified address item")
    first = buf[pos]
    if first < 0xFD:
        return first, pos + 1
    size = {0xFD: 2, 0xFE: 4, 0xFF: 8}[first]
    if pos + 1 + size > len(buf):
        raise _bad("truncated compactSize")
    value = int.from_bytes(buf[pos + 1 : pos + 1 + size], "little")
    minimum = {2: 0xFD, 4: 0x10000, 8: 0x100000000}[size]
    if value < minimum:
        raise _bad("non-canonical compactSize")
    return value, pos + 1 + size


def _write_compactsize(n: int) -> bytes:
    if n < 0xFD:
        return bytes([n])
    if n <= 0xFFFF:
        return b"\xfd" + n.to_bytes(2, "little")
    if n <= 0xFFFFFFFF:
        return b"\xfe" + n.to_bytes(4, "little")
    return b"\xff" + n.to_bytes(8, "little")


def _decode_unified(addr: str, hrp: str, payload: bytes, variant: str) -> AddressInfo:
    network, revision, flavour = UA_HRPS[hrp]
    if variant != "bech32m":
        raise _bad("unified addresses use Bech32m, not Bech32")
    if not MIN_LEN <= len(payload) <= MAX_LEN:
        raise _bad("unified address has an impossible length")
    raw = f4jumble_inv(payload)
    padding = hrp.encode().ljust(16, b"\x00")
    if raw[-16:] != padding:
        raise _bad("unified address padding does not match its prefix (corrupted or wrong network)")
    raw = raw[:-16]
    pos = 0
    last_tc = -1
    receivers: list[str] = []
    metadata: dict = {}
    typecodes: list[int] = []
    while pos < len(raw):
        tc, pos = _read_compactsize(raw, pos)
        ln, pos = _read_compactsize(raw, pos)
        if pos + ln > len(raw):
            raise _bad("unified address item runs past the end")
        value = raw[pos : pos + ln]
        pos += ln
        if tc <= last_tc:
            raise _bad("unified address items are not in ascending typecode order (or repeat)")
        last_tc = tc
        typecodes.append(tc)
        if tc in RECEIVER_LEN:
            if ln != RECEIVER_LEN[tc]:
                raise _bad(f"{TYPECODE_NAMES[tc]} receiver has length {ln}")
            receivers.append(TYPECODE_NAMES[tc])
        elif 0xC0 <= tc <= 0xFC:
            if 0xE0 <= tc <= 0xFC:
                if revision == 0:
                    raise _bad("revision 0 unified address carries MUST-understand metadata")
                if tc == TC_EXPIRY_HEIGHT and ln == 4:
                    metadata["expiry_height"] = int.from_bytes(value, "little")
                elif tc == TC_EXPIRY_TIME and ln == 8:
                    metadata["expiry_time"] = int.from_bytes(value, "little")
                else:
                    raise _bad(f"unsupported MUST-understand metadata typecode 0x{tc:02X}")
            # other metadata (0xC0..0xDF) is ignored, as ZIP 316 requires
        else:
            receivers.append(f"unknown-0x{tc:X}")
    non_metadata = [tc for tc in typecodes if not 0xC0 <= tc <= 0xFC]
    if not non_metadata:
        raise _bad("unified address has no receivers")
    if TC_P2PKH in typecodes and TC_P2SH in typecodes:
        raise _bad("unified address has both P2PKH and P2SH receivers")
    shielded = TC_SAPLING in typecodes or TC_ORCHARD in typecodes
    if revision == 0 and not shielded:
        raise _bad("revision 0 unified address has no shielded receiver")
    if flavour == "zu" and (TC_P2PKH in typecodes or TC_P2SH in typecodes):
        raise _bad("'zu' unified address must not contain transparent receivers")
    return AddressInfo(addr, "unified", network, tuple(receivers), revision, metadata)


def decode_address(addr: str) -> AddressInfo:
    """Validate ``addr`` and describe it, or raise :class:`Zip321Error`."""
    if not addr:
        raise Zip321Error("EMPTY_ADDRESS")
    if not addr.isascii() or not addr.isalnum():
        raise Zip321Error("ADDRESS_SYNTAX", "addresses contain only letters and digits")
    if "1" in addr:
        try:
            hrp, payload, variant = bech32_decode(addr)
        except EncodingError as exc:
            hrp = None
            bech_err = str(exc)
        else:
            if hrp in SAPLING_HRPS:
                if variant != "bech32":
                    raise _bad("Sapling addresses use Bech32, not Bech32m")
                if len(payload) != 43:
                    raise _bad("Sapling address payload must be 43 bytes")
                return AddressInfo(addr, "sapling", SAPLING_HRPS[hrp])
            if hrp in TEX_HRPS:
                if variant != "bech32m":
                    raise _bad("TEX addresses use Bech32m")
                if len(payload) != 20:
                    raise _bad("TEX address payload must be 20 bytes")
                return AddressInfo(addr, "tex", TEX_HRPS[hrp])
            if hrp in UA_HRPS:
                return _decode_unified(addr, hrp, payload, variant)
            raise _bad(f"unknown address prefix {hrp!r}")
        lower = addr.lower()
        known = tuple(SAPLING_HRPS) + tuple(TEX_HRPS) + tuple(UA_HRPS)
        if any(lower.startswith(h + "1") for h in known):
            raise _bad(bech_err)
    try:
        body = base58check_decode(addr)
    except EncodingError as exc:
        raise _bad(f"not a known address format ({exc})") from None
    prefix = body[:2]
    if prefix in SPROUT_PREFIXES:
        raise Zip321Error("SPROUT_NOT_ALLOWED", "Sprout address")
    if prefix in TRANSPARENT_PREFIXES:
        if len(body) != 22:
            raise _bad("transparent address payload must be 20 bytes")
        kind, network = TRANSPARENT_PREFIXES[prefix]
        return AddressInfo(addr, kind, network)
    raise _bad("unknown Base58Check prefix")


def guess_kind(addr: str) -> str | None:
    """Prefix-only guess, used when address validation is switched off."""
    a = addr.lower()
    if a.startswith(("tex1", "textest1")):
        return "tex"
    if addr.startswith(("t1", "tm")):
        return "p2pkh"
    if addr.startswith(("t3", "t2")):
        return "p2sh"
    if a.startswith(("zs1", "ztestsapling1", "zregtestsapling1")):
        return "sapling"
    if a.startswith(("u1", "utest1", "uregtest1", "zu1", "zutest1", "tu1", "tutest1")):
        return "unified"
    return None


# ---------------------------------------------------------------- encoders (for tests / tools)


def encode_transparent(kind: str, network: str, hash160: bytes) -> str:
    for prefix, (k, n) in TRANSPARENT_PREFIXES.items():
        if k == kind and n == ("test" if network == "regtest" else network):
            return base58check_encode(prefix + hash160)
    raise ValueError("unknown kind/network")


def encode_sapling(network: str, raw43: bytes) -> str:
    hrp = {v: k for k, v in SAPLING_HRPS.items()}[network]
    return bech32_encode(hrp, raw43, "bech32")


def encode_tex(network: str, hash160: bytes) -> str:
    hrp = {v: k for k, v in TEX_HRPS.items()}[network]
    return bech32_encode(hrp, hash160, "bech32m")


def encode_unified(hrp: str, items: dict[int, bytes]) -> str:
    """Encode a Unified Address from ``{typecode: bytes}`` (no validation)."""
    raw = b"".join(_write_compactsize(tc) + _write_compactsize(len(v)) + v for tc, v in sorted(items.items()))
    raw += hrp.encode().ljust(16, b"\x00")
    return bech32_encode(hrp, f4jumble(raw), "bech32m")
