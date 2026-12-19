"""F4Jumble and its inverse, as specified in ZIP 316 ("Jumbling").

Unified Addresses are F4Jumble'd before Bech32m encoding, so decoding a UA
(to learn which receivers it holds, for example whether it has an Orchard
receiver) requires the inverse. Implemented from the ZIP with hashlib's
BLAKE2b, which supports personalization.
"""

from __future__ import annotations

import hashlib

L_H = 64
MIN_LEN = 38
MAX_LEN = (2**16 + 1) * L_H  # 4194368


def _h(i: int, u: bytes, length: int) -> bytes:
    person = b"UA_F4Jumble_H" + bytes([i, 0, 0])
    return hashlib.blake2b(u, digest_size=length, person=person).digest()


def _g(i: int, u: bytes, length: int) -> bytes:
    out = bytearray()
    j = 0
    while len(out) < length:
        person = b"UA_F4Jumble_G" + bytes([i]) + j.to_bytes(2, "little")
        out += hashlib.blake2b(u, digest_size=64, person=person).digest()
        j += 1
    return bytes(out[:length])


def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def _split(m: bytes) -> tuple[int, int]:
    if not MIN_LEN <= len(m) <= MAX_LEN:
        raise ValueError(f"F4Jumble input length {len(m)} is outside [{MIN_LEN}, {MAX_LEN}]")
    l_l = min(L_H, len(m) // 2)
    return l_l, len(m) - l_l


def f4jumble(m: bytes) -> bytes:
    l_l, l_r = _split(m)
    a, b = m[:l_l], m[l_l:]
    x = _xor(b, _g(0, a, l_r))
    y = _xor(a, _h(0, x, l_l))
    d = _xor(x, _g(1, y, l_r))
    c = _xor(y, _h(1, d, l_l))
    return c + d


def f4jumble_inv(m: bytes) -> bytes:
    l_l, l_r = _split(m)
    c, d = m[:l_l], m[l_l:]
    y = _xor(c, _h(1, d, l_l))
    x = _xor(d, _g(1, y, l_r))
    a = _xor(y, _h(0, x, l_l))
    b = _xor(x, _g(0, a, l_r))
    return a + b
