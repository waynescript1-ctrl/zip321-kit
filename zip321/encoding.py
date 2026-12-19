"""Low-level encodings used by Zcash addresses and ZIP 321.

* Bech32 / Bech32m (BIP 173 / BIP 350, with the ZIP 173 rule that the
  90-character limit is not applied).
* Base58Check (used by transparent and Sprout addresses).
* Unpadded base64url (RFC 4648 section 5, as required by ZIP 321 for memos).

Everything here is written from the specifications for this project and
uses only the Python standard library.
"""

from __future__ import annotations

import hashlib

# ---------------------------------------------------------------- Bech32(m)

BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_BECH32_REV = {c: i for i, c in enumerate(BECH32_CHARSET)}
BECH32_CONST = 1
BECH32M_CONST = 0x2BC830A3


class EncodingError(ValueError):
    """Raised when a string is not a valid instance of an encoding."""


def _polymod(values: list[int]) -> int:
    gen = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    chk = 1
    for v in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i in range(5):
            if (top >> i) & 1:
                chk ^= gen[i]
    return chk


def _hrp_expand(hrp: str) -> list[int]:
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def convertbits(data: bytes | list[int], frombits: int, tobits: int, pad: bool) -> list[int]:
    acc = 0
    bits = 0
    out: list[int] = []
    maxv = (1 << tobits) - 1
    for value in data:
        if value < 0 or value >> frombits:
            raise EncodingError("value out of range")
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            out.append((acc >> bits) & maxv)
    if pad:
        if bits:
            out.append((acc << (tobits - bits)) & maxv)
    elif bits >= frombits or ((acc << (tobits - bits)) & maxv):
        raise EncodingError("invalid padding in 5-bit data")
    return out


def bech32_decode(s: str) -> tuple[str, bytes, str]:
    """Decode a Bech32 or Bech32m string.

    Returns ``(hrp, data_bytes, variant)`` where variant is ``"bech32"`` or
    ``"bech32m"``. The HRP is returned in lower case. No length limit is
    applied (ZIP 173 / ZIP 316).
    """
    if any(ord(c) < 33 or ord(c) > 126 for c in s):
        raise EncodingError("character outside printable US-ASCII")
    if s.lower() != s and s.upper() != s:
        raise EncodingError("mixed upper and lower case")
    s = s.lower()
    pos = s.rfind("1")
    if pos < 1 or pos + 7 > len(s):
        raise EncodingError("missing separator or checksum")
    hrp = s[:pos]
    try:
        data = [_BECH32_REV[c] for c in s[pos + 1 :]]
    except KeyError as exc:
        raise EncodingError(f"character {exc.args[0]!r} is not in the Bech32 alphabet") from None
    const = _polymod(_hrp_expand(hrp) + data)
    if const == BECH32_CONST:
        variant = "bech32"
    elif const == BECH32M_CONST:
        variant = "bech32m"
    else:
        raise EncodingError("checksum mismatch")
    payload = bytes(convertbits(data[:-6], 5, 8, False))
    return hrp, payload, variant


def bech32_encode(hrp: str, payload: bytes, variant: str = "bech32") -> str:
    const = BECH32M_CONST if variant == "bech32m" else BECH32_CONST
    data = convertbits(payload, 8, 5, True)
    polymod = _polymod(_hrp_expand(hrp) + data + [0] * 6) ^ const
    checksum = [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(BECH32_CHARSET[d] for d in data + checksum)


# ---------------------------------------------------------------- Base58Check

B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_REV = {c: i for i, c in enumerate(B58_ALPHABET)}


def _dsha256(b: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(b).digest()).digest()


def base58_decode(s: str) -> bytes:
    n = 0
    for c in s:
        try:
            n = n * 58 + _B58_REV[c]
        except KeyError:
            raise EncodingError(f"character {c!r} is not in the Base58 alphabet") from None
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    zeros = len(s) - len(s.lstrip("1"))
    return b"\x00" * zeros + body


def base58_encode(b: bytes) -> str:
    n = int.from_bytes(b, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = B58_ALPHABET[r] + out
    zeros = len(b) - len(b.lstrip(b"\x00"))
    return "1" * zeros + out


def base58check_decode(s: str) -> bytes:
    raw = base58_decode(s)
    if len(raw) < 5:
        raise EncodingError("too short for Base58Check")
    body, check = raw[:-4], raw[-4:]
    if _dsha256(body)[:4] != check:
        raise EncodingError("checksum mismatch")
    return body


def base58check_encode(body: bytes) -> str:
    return base58_encode(body + _dsha256(body)[:4])


# ---------------------------------------------------------------- base64url

B64URL_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
_B64_REV = {c: i for i, c in enumerate(B64URL_ALPHABET)}


def b64url_encode(b: bytes) -> str:
    """Unpadded base64url."""
    out = []
    for i in range(0, len(b), 3):
        chunk = b[i : i + 3]
        n = int.from_bytes(chunk + b"\x00" * (3 - len(chunk)), "big")
        chars = [B64URL_ALPHABET[(n >> s) & 63] for s in (18, 12, 6, 0)]
        out.append("".join(chars[: len(chunk) + 1]))
    return "".join(out)


def b64url_decode(s: str) -> bytes:
    """Strict unpadded base64url decoding.

    Rejects ``+``, ``/`` and ``=`` (ZIP 321: "Implementations MUST NOT accept
    the characters +, / and = that occur only in the usual base64"),
    impossible lengths, and non-canonical encodings whose unused trailing
    bits are not zero.
    """
    for c in s:
        if c in "+/":
            raise EncodingError(f"character {c!r} belongs to standard base64, not base64url")
        if c == "=":
            raise EncodingError("padding '=' is not allowed")
        if c not in _B64_REV:
            raise EncodingError(f"character {c!r} is not in the base64url alphabet")
    if len(s) % 4 == 1:
        raise EncodingError("impossible length for base64url")
    out = bytearray()
    for i in range(0, len(s), 4):
        chunk = s[i : i + 4]
        n = 0
        for c in chunk:
            n = (n << 6) | _B64_REV[c]
        n <<= 6 * (4 - len(chunk))
        nbytes = len(chunk) - 1 if len(chunk) < 4 else 3
        full = n.to_bytes(3, "big")
        if len(chunk) < 4 and int.from_bytes(full[nbytes:], "big"):
            raise EncodingError("non-canonical encoding (unused bits are not zero)")
        out += full[:nbytes]
    return bytes(out)
