"""Check a built transaction against the payment request it is meant to pay, before it is broadcast.

``zip321 guard`` reads the request. This module reads the transaction a wallet built from it: a
raw v5 (ZIP 225) or v6 transaction (v5 plus an Ironwood bundle), signed or not, not yet sent.
With the payer's Unified Full Viewing Key it answers MATCH or MISMATCH, with reasons:

* transparent outputs are decoded in full (P2PKH and P2SH scripts back to addresses);
* Orchard and Ironwood outputs are opened with the keys of the UFVK: the internal incoming viewing
  key (ZIP 32) opens change, which librustzcash wallets encrypt to the wallet's internal address
  only; the external IVK opens payments to the wallet's own addresses; the outgoing viewing key
  opens what it pays to others (``out_ciphertext`` gives pk_d and esk, esk opens the note);
* every opened note is checked the way a wallet checks a note it receives: the ephemeral key is
  [esk] g_d for the esk its rseed gives, and the action's note commitment (cmx) is recomputed with
  Sinsemilla (ZIP 2005 rcm for Ironwood notes, lead byte 0x03). A ciphertext that describes another
  note than the one committed on chain is NOTE_MISMATCH;
* the fee is the value the transaction leaves unspent: transparent in - transparent out + the value
  balance of each shielded bundle, compared with the ZIP 317 conventional fee;
* every output must be accounted for: a payment of the request (right receiver, exact amount,
  exact memo), change the internal IVK proves is this wallet's, or an address the owner listed.

Sapling outputs are opened with the external Sapling IVK and OVK of the UFVK (zip321/sapling.py: Jubjub,
the windowed Pedersen note commitment cmu recomputed); the internal Sapling keys are not derived.

Pure Python, standard library only: Pallas and Jubjub arithmetic, hash-to-curve, Sinsemilla, Pedersen
hashes, ChaCha20-Poly1305.

What it does NOT check (docs/TXCHECK.md): Sapling change (ZIP 32 internal Sapling keys); the values of transparent inputs, unless the caller gives them; the zk proofs, the
signatures and the value commitments (a node checks those). An output no key opens (zero-value
padding looks like that) is allowed only when the caller gives the total value of the shielded
notes the transaction spends and the balance proves the unopened outputs carry 0.
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from dataclasses import dataclass, field
from functools import lru_cache

from . import sapling as _sap
from .address import (TC_ORCHARD, TC_P2PKH, TC_P2SH, TC_SAPLING, _read_compactsize, encode_sapling,
                      encode_transparent, encode_unified)
from .encoding import EncodingError, bech32_decode
from .errors import Zip321Error
from .f4jumble import f4jumble_inv
from .uri import parse

MATCH, MISMATCH = "MATCH", "MISMATCH"
MEMO_SIZE = 512

REASONS = {
    "INVALID_TX": "the transaction cannot be read",
    "INVALID_URI": "the payment request is not a valid ZIP 321 request",
    "INVALID_KEY": "the viewing key is not a Unified Full Viewing Key with an Orchard key",
    "WRONG_NETWORK": "the request and the viewing key are for different networks",
    "RECIPIENT_MISSING": "no output pays this recipient",
    "AMOUNT_MISMATCH": "the output to this recipient has another amount than the request",
    "MEMO_MISMATCH": "the memo in the transaction is not the memo of the request",
    "EXTRA_OUTPUT": "an output pays someone the request does not name, and it is not change",
    "DUPLICATE_OUTPUT": "a second output pays a recipient of the request",
    "UNREADABLE_OUTPUT": "an output no key opens: it may carry value to anyone",
    "HIDDEN_VALUE": "the balance shows value in outputs no key opens",
    "SPENT_MISMATCH": "the given spent value is smaller than what the transaction pays out",
    "FEE_UNKNOWN": "the transaction spends transparent inputs whose values were not given",
    "FEE_TOO_HIGH": "the fee is above the ZIP 317 fee, even by the old 5000-zat rule (or above the given maximum)",
    "NEGATIVE_FEE": "the outputs are worth more than the inputs",
    "NOTE_MISMATCH": "an output's ciphertext does not describe the note committed on chain",
}
WARNINGS = {
    "FEE_BELOW_ZIP317": "the fee is below the ZIP 317 conventional fee: nodes may not relay it",
    "FEE_ABOVE_CONVENTIONAL": "the fee follows the old 5000-zat ZIP 317 rule, above the conventional fee since ZIP 2009",
    "MEMO_ADDED": "the request has no memo but the transaction carries one",
    "AMOUNT_NOT_IN_REQUEST": "the request gives no amount for this payment, so any amount matches",
    "POOL_DOWNGRADE": "the payment uses a less private receiver of the Unified Address than it could",
    "PADDING_OUTPUTS": "outputs no key opens are padding: the balance proves they carry 0",
}


class TxFormatError(ValueError):
    pass


# ---------------------------------------------------------------- ChaCha20-Poly1305 (RFC 8439)


def _rotl(v: int, c: int) -> int:
    return ((v << c) & 0xFFFFFFFF) | (v >> (32 - c))


def _chacha_block(key: bytes, counter: int, nonce: bytes) -> bytes:
    s = [0x61707865, 0x3320646E, 0x79622D32, 0x6B206574, *struct.unpack("<8I", key), counter, *struct.unpack("<3I", nonce)]
    x = list(s)
    for _ in range(10):
        for a, b, c, d in ((0, 4, 8, 12), (1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15),
                           (0, 5, 10, 15), (1, 6, 11, 12), (2, 7, 8, 13), (3, 4, 9, 14)):
            x[a] = (x[a] + x[b]) & 0xFFFFFFFF; x[d] = _rotl(x[d] ^ x[a], 16)
            x[c] = (x[c] + x[d]) & 0xFFFFFFFF; x[b] = _rotl(x[b] ^ x[c], 12)
            x[a] = (x[a] + x[b]) & 0xFFFFFFFF; x[d] = _rotl(x[d] ^ x[a], 8)
            x[c] = (x[c] + x[d]) & 0xFFFFFFFF; x[b] = _rotl(x[b] ^ x[c], 7)
    return struct.pack("<16I", *((x[i] + s[i]) & 0xFFFFFFFF for i in range(16)))


def _chacha20_xor(key: bytes, counter: int, nonce: bytes, data: bytes) -> bytes:
    out = bytearray()
    for i in range(0, len(data), 64):
        block = _chacha_block(key, counter + i // 64, nonce)
        out += bytes(a ^ b for a, b in zip(data[i:i + 64], block))
    return bytes(out)


def _poly1305(key: bytes, msg: bytes) -> bytes:
    r = int.from_bytes(key[:16], "little") & 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(key[16:], "little")
    p, acc = (1 << 130) - 5, 0
    for i in range(0, len(msg), 16):
        n = int.from_bytes(msg[i:i + 16] + b"\x01", "little")
        acc = (acc + n) * r % p
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, "little")


def _aead_mac(key: bytes, nonce: bytes, ct: bytes) -> bytes:
    otk = _chacha_block(key, 0, nonce)[:32]
    pad = b"\x00" * (-len(ct) % 16)
    return _poly1305(otk, ct + pad + struct.pack("<QQ", 0, len(ct)))


def aead_encrypt(key: bytes, plaintext: bytes, nonce: bytes = b"\x00" * 12) -> bytes:
    ct = _chacha20_xor(key, 1, nonce, plaintext)
    return ct + _aead_mac(key, nonce, ct)


def aead_decrypt(key: bytes, sealed: bytes, nonce: bytes = b"\x00" * 12) -> bytes | None:
    """ChaCha20-Poly1305 with no associated data; None when the tag does not verify."""
    ct, tag = sealed[:-16], sealed[-16:]
    if not hmac.compare_digest(_aead_mac(key, nonce, ct), tag):
        return None
    return _chacha20_xor(key, 1, nonce, ct)


# ---------------------------------------------------------------- Pallas (y^2 = x^3 + 5)

P = 0x40000000000000000000000000000000224698FC094CF91B992D30ED00000001
Q = 0x40000000000000000000000000000000224698FC0994A8DD8C46EB2100000001
_NONRESIDUE = 5  # the multiplicative generator of the Pallas base field


def _sqrt(a: int) -> int | None:
    """Tonelli-Shanks in F_p (p - 1 = 2^32 * t)."""
    a %= P
    if a == 0:
        return 0
    if pow(a, (P - 1) // 2, P) != 1:
        return None
    s, t = 0, P - 1
    while t % 2 == 0:
        s, t = s + 1, t // 2
    m, c, x, b = s, pow(_NONRESIDUE, t, P), pow(a, (t + 1) // 2, P), pow(a, t, P)
    while b != 1:
        i, b2 = 1, b * b % P
        while b2 != 1:
            i, b2 = i + 1, b2 * b2 % P
        f = pow(c, 1 << (m - i - 1), P)
        m, c, x, b = i, f * f % P, x * f % P, b * f * f % P
    return x


def point_decode(b: bytes):
    """A Pallas point from its 32-byte encoding (x, sign of y in bit 255); None if not a point.

    The identity is not accepted (no diversified key or shared secret of a note is the identity)."""
    if len(b) != 32:
        return None
    v = int.from_bytes(b, "little")
    sign, x = v >> 255, v & ((1 << 255) - 1)
    if x >= P:
        return None
    y = _sqrt(x * x * x + 5)
    if y is None:
        return None
    if (y & 1) != sign:
        y = P - y
    return (x, y)


def point_encode(pt) -> bytes:
    if pt is None:
        return b"\x00" * 32
    x, y = pt
    return (x | ((y & 1) << 255)).to_bytes(32, "little")


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return None
        lam = 3 * x1 * x1 * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return (x3, (lam * (x1 - x3) - y1) % P)


def point_mul(k: int, pt):
    acc = None
    for bit in bin(k % Q)[2:]:
        acc = _add(acc, acc)
        if bit == "1":
            acc = _add(acc, pt)
    return acc


# ---------------------------------------------------------------- GroupHash^P (hash-to-curve) and Sinsemilla
# As pasta_curves implements it: hash_to_field with BLAKE2b-512 (expand_message_xmd), simplified SWU on
# iso-Pallas (y^2 = x^3 + A x + 1265, Z = -13), the 3-isogeny to Pallas. Constants from pasta_curves.

_ISO_A = 0x18354A2EB0EA8C9C49BE2D7258370742B74134581A27A59F92BB4B0B657A014B
_ISO_B = 1265
_SWU_Z = P - 13
_ISO = [int(h, 16) for h in (
    "0e38e38e38e38e38e38e38e38e38e38e4081775473d8375b775f6034aaaaaaab",
    "3509afd51872d88e267c7ffa51cf412a0f93b82ee4b994958cf863b02814fb76",
    "17329b9ec525375398c7d7ac3d98fd13380af066cfeb6d690eb64faef37ea4f7",
    "1c71c71c71c71c71c71c71c71c71c71c8102eea8e7b06eb6eebec06955555580",
    "1d572e7ddc099cff5a607fcce0494a799c434ac1c96b6980c47f2ab668bcd71f",
    "325669becaecd5d11d13bf2a7f22b105b4abf9fb9a1fc81c2aa3af1eae5b6604",
    "1a12f684bda12f684bda12f684bda12f7642b01ad461bad25ad985b5e38e38e4",
    "1a84d7ea8c396c47133e3ffd28e7a09507c9dc17725cca4ac67c31d8140a7dbb",
    "3fb98ff0d2ddcadd303216cce1db9ff11765e924f745937802e2be87d225b234",
    "025ed097b425ed097b425ed097b425ed0ac03e8e134eb3e493e53ab371c71c4f",
    "0c02c5bcca0e6b7f0790bfb3506defb65941a3a4a97aa1b35a28279b1d1b42ae",
    "17033d3c60c68173573b3d7f7d681310d976bbfabbc5661d4d90ab820b12320a",
    "40000000000000000000000000000000224698fc094cf91b992d30ecfffffde5",
)]


def _hash_to_field(prefix: str, msg: bytes) -> tuple[int, int]:
    dst = prefix.encode() + b"-pallas_XMD:BLAKE2b_SSWU_RO_"
    tag = dst + bytes([len(dst)])

    def h(d: bytes) -> bytes:
        return hashlib.blake2b(d, digest_size=64).digest()

    b0 = h(b"\x00" * 128 + msg + bytes([0, 128, 0]) + tag)
    b1 = h(b0 + b"\x01" + tag)
    b2 = h(bytes(x ^ y for x, y in zip(b0, b1)) + b"\x02" + tag)
    return int.from_bytes(b1, "big") % P, int.from_bytes(b2, "big") % P


def _swu(u: int) -> tuple[int, int]:
    """Simplified SWU onto iso-Pallas (RFC 9380 6.6.2), sgn0 = parity."""
    z_u2 = _SWU_Z * u * u % P
    ta = (z_u2 * z_u2 + z_u2) % P
    if ta == 0:
        x1 = _ISO_B * pow(_SWU_Z * _ISO_A, -1, P) % P
    else:
        x1 = (-_ISO_B) * pow(_ISO_A, -1, P) * (1 + pow(ta, -1, P)) % P
    gx1 = (x1 * x1 * x1 + _ISO_A * x1 + _ISO_B) % P
    y = _sqrt(gx1)
    x = x1
    if y is None:
        x = z_u2 * x1 % P
        y = _sqrt((x * x * x + _ISO_A * x + _ISO_B) % P)
    if (u & 1) != (y & 1):
        y = P - y if y else 0
    return x, y


def _add_iso(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return None
        lam = (3 * x1 * x1 + _ISO_A) * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return (x3, (lam * (x1 - x3) - y1) % P)


def _iso_map(pt):
    if pt is None:
        return None
    x, y = pt
    k = _ISO
    num_x = ((k[0] * x + k[1]) * x + k[2]) * x + k[3]
    div_x = (x + k[4]) * x + k[5]
    num_y = (((k[6] * x + k[7]) * x + k[8]) * x + k[9]) * y
    div_y = ((x + k[10]) * x + k[11]) * x + k[12]
    return (num_x * pow(div_x, -1, P) % P, num_y * pow(div_y, -1, P) % P)


@lru_cache(maxsize=4096)
def group_hash(prefix: str, msg: bytes):
    """GroupHash^P(prefix, msg): pallas::Point::hash_to_curve(prefix)(msg)."""
    u0, u1 = _hash_to_field(prefix, msg)
    return _iso_map(_add_iso(_swu(u0), _swu(u1)))


def _bits(value: int, n: int) -> list[int]:
    return [(value >> i) & 1 for i in range(n)]


def _bytes_bits(b: bytes) -> list[int]:
    return _bits(int.from_bytes(b, "little"), 8 * len(b))


def sinsemilla_commit(domain: str, bits: list[int], r: int):
    """SinsemillaCommit_r(D, M) = SinsemillaHashToPoint(D-M, M) + [r] GroupHash(D-r, "")."""
    bits = bits + [0] * (-len(bits) % 10)
    acc = group_hash("z.cash:SinsemillaQ", (domain + "-M").encode())
    for i in range(0, len(bits), 10):
        j = sum(bits[i + k] << k for k in range(10))
        acc = _add(_add(acc, group_hash("z.cash:SinsemillaS", j.to_bytes(4, "little"))), acc)
    return _add(acc, point_mul(r, group_hash(domain + "-r", b"")))


def _to_scalar(b: bytes) -> int:
    return int.from_bytes(b, "little") % Q


def commit_ivk(ak: bytes, nk: bytes, rivk: bytes) -> int:
    """ivk = Commit^ivk_rivk(Extract(ak), nk): a scalar."""
    ak_x = int.from_bytes(ak, "little") & ((1 << 255) - 1)
    pt = sinsemilla_commit("z.cash:Orchard-CommitIvk", _bits(ak_x, 255) + _bits(int.from_bytes(nk, "little"), 255),
                           int.from_bytes(rivk, "little"))
    return 0 if pt is None else pt[0]


def diversify_hash(d: bytes):
    g = group_hash("z.cash:Orchard-gd", d)
    return g if g is not None else group_hash("z.cash:Orchard-gd", b"")


def note_cmx(g_d, pk_d, value: int, rho: bytes, rseed: bytes, lead_byte: int = 2) -> bytes:
    """x-coordinate of NoteCommit^Orchard for a note with this rseed and rho (the action's nullifier).

    Lead byte 0x02: rcm = ToScalar(PRF^expand_rseed([5] || rho)). Lead byte 0x03 (Ironwood, ZIP 2005):
    rcm = ToScalar(PRF^expand_rseed([0x0B] || g_d || pk_d || v || rho || psi)), binding rcm to the whole note."""
    psi = int.from_bytes(_prf_expand(rseed, b"\x09" + rho), "little") % P
    if lead_byte == 3:
        rcm = _to_scalar(_prf_expand(rseed, b"\x0b" + point_encode(g_d) + point_encode(pk_d) + struct.pack("<Q", value)
                                     + rho + psi.to_bytes(32, "little")))
    else:
        rcm = _to_scalar(_prf_expand(rseed, b"\x05" + rho))
    bits = (_bytes_bits(point_encode(g_d)) + _bytes_bits(point_encode(pk_d)) + _bits(value, 64)
            + _bits(int.from_bytes(rho, "little"), 255) + _bits(psi, 255))
    cm = sinsemilla_commit("z.cash:Orchard-NoteCommit", bits, rcm)
    return b"\x00" * 32 if cm is None else cm[0].to_bytes(32, "little")


# ---------------------------------------------------------------- keys


def _blake2b(person: bytes, data: bytes, size: int = 32) -> bytes:
    return hashlib.blake2b(data, digest_size=size, person=person).digest()


def _prf_expand(sk: bytes, t: bytes) -> bytes:
    return _blake2b(b"Zcash_ExpandSeed", sk + t, 64)


@dataclass(frozen=True)
class ViewingKeys:
    network: str
    orchard_ovk: bytes | None  # external
    orchard_ovk_internal: bytes | None
    has_sapling: bool = False
    has_transparent: bool = False
    orchard_ivk: int | None = None  # external
    orchard_ivk_internal: int | None = None  # change goes to the internal address
    sapling_ivk: int | None = None  # external only (ZIP 32 internal Sapling keys are not derived)
    sapling_ovk: bytes | None = None


UFVK_HRPS = {"uview": "main", "uviewtest": "test", "uviewregtest": "regtest"}


def _orchard_ovk(ak: bytes, nk: bytes, rivk: bytes) -> bytes:
    """ovk of an Orchard full viewing key (protocol spec 4.2.3): the last half of PRF^expand_rivk([0x82] || ak || nk)."""
    return _prf_expand(rivk, b"\x82" + ak + nk)[32:]


def parse_ufvk(ufvk: str) -> ViewingKeys:
    """The outgoing viewing keys of a Unified Full Viewing Key (ZIP 316, revision 0)."""
    try:
        hrp, payload, variant = bech32_decode(ufvk.strip())
    except EncodingError as exc:
        raise ValueError(f"not Bech32m: {exc}") from None
    if hrp not in UFVK_HRPS or variant != "bech32m":
        raise ValueError(f"not a Unified Full Viewing Key (prefix {hrp!r})")
    raw = f4jumble_inv(payload)
    pad = hrp.encode().ljust(16, b"\x00")
    if raw[-16:] != pad:
        raise ValueError("bad padding")
    raw, pos, items = raw[:-16], 0, {}
    while pos < len(raw):
        tc, pos = _read_compactsize(raw, pos)
        ln, pos = _read_compactsize(raw, pos)
        items[tc] = raw[pos:pos + ln]
        pos += ln
        if pos > len(raw):
            raise ValueError("truncated item")
    fvk = items.get(TC_ORCHARD)
    ovk = ovk_int = ivk = ivk_int = None
    if fvk is not None:
        if len(fvk) != 96:
            raise ValueError("Orchard key is not 96 bytes")
        ak, nk, rivk = fvk[:32], fvk[32:64], fvk[64:]
        if point_decode(ak) is None or int.from_bytes(nk, "little") >= P or int.from_bytes(rivk, "little") >= Q:
            raise ValueError("the Orchard key is not a valid full viewing key")
        ovk = _orchard_ovk(ak, nk, rivk)
        # ZIP 32: rivk_internal = ToScalar(PRF^expand_rivk([0x83] || ak || nk)), the internal key is (ak, nk, rivk_internal)
        rivk_int = (int.from_bytes(_prf_expand(rivk, b"\x83" + ak + nk), "little") % Q).to_bytes(32, "little")
        ovk_int = _orchard_ovk(ak, nk, rivk_int)
        ivk, ivk_int = commit_ivk(ak, nk, rivk), commit_ivk(ak, nk, rivk_int)
    s_ivk = s_ovk = None
    if TC_SAPLING in items:
        sk = _sap.sapling_keys(items[TC_SAPLING])
        s_ivk, s_ovk = sk.ivk, sk.ovk
    return ViewingKeys(UFVK_HRPS[hrp], ovk, ovk_int, TC_SAPLING in items, TC_P2PKH in items, ivk, ivk_int, s_ivk, s_ovk)


# ---------------------------------------------------------------- note recovery


@dataclass
class Recovered:
    recipient: bytes  # 43 bytes, d || pk_d: the Orchard receiver of a Unified Address
    value: int
    memo: bytes  # 512 bytes
    lead_byte: int
    key: str  # "external" | "internal"


@dataclass
class Opened:
    recipient: bytes  # 43 bytes, d || pk_d: the Orchard receiver of a Unified Address
    value: int
    memo: bytes  # 512 bytes
    lead_byte: int
    epk_ok: bool  # epk = [esk] g_d and esk is the one rseed gives (as zcash_note_encryption checks)
    cmx_ok: bool  # the note commitment of the action commits to exactly this note


def _note_checks(d: bytes, pk_d, value: int, rseed: bytes, nf: bytes, cmx: bytes, epk: bytes, esk: int | None,
                 lead: int) -> tuple[bool, bool]:
    g_d = diversify_hash(d)
    esk_r = _to_scalar(_prf_expand(rseed, b"\x04" + nf))
    epk_ok = (esk is None or esk == esk_r) and point_encode(point_mul(esk_r, g_d)) == epk
    return epk_ok, note_cmx(g_d, pk_d, value, nf, rseed, lead) == cmx


def open_with_ovk(ovk: bytes, cv: bytes, nf: bytes, cmx: bytes, epk: bytes, enc: bytes, out: bytes) -> Opened | None:
    """Open an Orchard-protocol output as its sender, with an outgoing viewing key."""
    ock = _blake2b(b"Zcash_Orchardock", ovk + cv + cmx + epk)
    op = aead_decrypt(ock, out)
    if op is None:
        return None
    pk_d_bytes, esk = op[:32], int.from_bytes(op[32:], "little")
    pk_d = point_decode(pk_d_bytes)
    if pk_d is None or esk >= Q:
        return None
    key = _blake2b(b"Zcash_OrchardKDF", point_encode(point_mul(esk, pk_d)) + epk)
    np = aead_decrypt(key, enc)
    if np is None or np[0] not in (0x02, 0x03):
        return None
    value, rseed = int.from_bytes(np[12:20], "little"), np[20:52]
    epk_ok, cmx_ok = _note_checks(np[1:12], pk_d, value, rseed, nf, cmx, epk, esk, np[0])
    return Opened(np[1:12] + pk_d_bytes, value, np[52:52 + MEMO_SIZE], np[0], epk_ok, cmx_ok)


def open_with_ivk(ivk: int, nf: bytes, cmx: bytes, epk: bytes, enc: bytes) -> Opened | None:
    """Open an Orchard-protocol output as its recipient, with an incoming viewing key (trial decryption)."""
    epk_pt = point_decode(epk)
    if epk_pt is None:
        return None
    key = _blake2b(b"Zcash_OrchardKDF", point_encode(point_mul(ivk, epk_pt)) + epk)
    np = aead_decrypt(key, enc)
    if np is None or np[0] not in (0x02, 0x03):
        return None
    d, value, rseed = np[1:12], int.from_bytes(np[12:20], "little"), np[20:52]
    pk_d = point_mul(ivk, diversify_hash(d))
    if pk_d is None:
        return None
    epk_ok, cmx_ok = _note_checks(d, pk_d, value, rseed, nf, cmx, epk, None, np[0])
    return Opened(d + point_encode(pk_d), value, np[52:52 + MEMO_SIZE], np[0], epk_ok, cmx_ok)


# ---------------------------------------------------------------- transaction parsing


class _Reader:
    def __init__(self, b: bytes):
        self.b, self.pos = b, 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.b):
            raise TxFormatError(f"truncated at byte {self.pos} (wanted {n} more)")
        out = self.b[self.pos:self.pos + n]
        self.pos += n
        return out

    def u32(self) -> int:
        return struct.unpack("<I", self.take(4))[0]

    def i64(self) -> int:
        return struct.unpack("<q", self.take(8))[0]

    def compact(self) -> int:
        try:
            n, self.pos = _read_compactsize(self.b, self.pos)
        except Zip321Error:
            raise TxFormatError(f"bad CompactSize at byte {self.pos}") from None
        if n > len(self.b):
            raise TxFormatError(f"count {n} is larger than the transaction")
        return n

    def varbytes(self) -> bytes:
        return self.take(self.compact())


@dataclass
class Action:
    pool: str  # orchard | ironwood
    cv: bytes
    nullifier: bytes
    cmx: bytes
    epk: bytes
    enc: bytes
    out: bytes


@dataclass
class SaplingOutput:
    cv: bytes
    cmu: bytes
    epk: bytes
    enc: bytes
    out: bytes


@dataclass
class Tx:
    version: int
    group_id: int
    branch_id: int
    lock_time: int
    expiry_height: int
    tin: list = field(default_factory=list)  # (prevout txid hex, index, script, serialized size)
    tout: list = field(default_factory=list)  # (value, script, serialized size)
    sapling_spends: int = 0
    sapling_outputs: int = 0
    value_balance: dict = field(default_factory=dict)  # pool -> zat
    actions: list = field(default_factory=list)
    signed: bool = True
    sapling_outs: list = field(default_factory=list)  # SaplingOutput

    @property
    def shielded_balance(self) -> int:
        return sum(self.value_balance.values())


def _read_orchard_bundle(r: _Reader, tx: Tx, pool: str) -> None:
    n = r.compact()
    if n == 0:
        return
    acts = []
    for _ in range(n):
        cv, nf, _rk, cmx, epk = (r.take(32) for _ in range(5))
        acts.append(Action(pool, cv, nf, cmx, epk, r.take(580), r.take(80)))
    r.take(1)  # flags
    tx.value_balance[pool] = r.i64()
    r.take(32)  # anchor
    r.varbytes()  # proof
    sigs = r.take(64 * n)
    binding = r.take(64)
    tx.signed = tx.signed and any(sigs) and any(binding)
    tx.actions += acts


def parse_tx(raw: bytes) -> Tx:
    """A v5 (ZIP 225) or v6 transaction: v6 is v5 with an Ironwood bundle after the Orchard one."""
    r = _Reader(raw)
    header = r.u32()
    version = header & 0x7FFFFFFF
    if not header >> 31 or version not in (5, 6):
        raise TxFormatError(f"transaction version {version} is not supported (v5 or v6 only)")
    tx = Tx(version, r.u32(), r.u32(), r.u32(), r.u32())
    for _ in range(r.compact()):
        start = r.pos
        txid, idx = r.take(32)[::-1].hex(), r.u32()
        script = r.varbytes()
        r.take(4)
        tx.tin.append((txid, idx, script, r.pos - start))
    for _ in range(r.compact()):
        start = r.pos
        value = r.i64()
        script = r.varbytes()
        tx.tout.append((value, script, r.pos - start))
    ns = r.compact()
    r.take(96 * ns)
    no = r.compact()
    for _ in range(no):
        cv, cmu, epk = r.take(32), r.take(32), r.take(32)
        tx.sapling_outs.append(SaplingOutput(cv, cmu, epk, r.take(580), r.take(80)))
    tx.sapling_spends, tx.sapling_outputs = ns, no
    if ns + no:
        tx.value_balance["sapling"] = r.i64()
    if ns:
        r.take(32)
    r.take(192 * ns + 64 * ns + 192 * no)
    if ns + no:
        r.take(64)
    _read_orchard_bundle(r, tx, "orchard")
    if version == 6:
        _read_orchard_bundle(r, tx, "ironwood")
    if r.pos != len(raw):
        raise TxFormatError(f"{len(raw) - r.pos} bytes left after the transaction")
    return tx


def script_receiver(script: bytes) -> tuple[str, bytes] | None:
    if len(script) == 25 and script[:3] == b"\x76\xa9\x14" and script[23:] == b"\x88\xac":
        return ("p2pkh", script[3:23])
    if len(script) == 23 and script[:2] == b"\xa9\x14" and script[22] == 0x87:
        return ("p2sh", script[2:22])
    return None


# ZIP 317 Revision 2 (ZIP 2009): the marginal fee drops from 5000 to 1000 zat at these heights
FEE_REDUCTION_HEIGHT = {"main": 3_590_000, "test": 4_465_026}


def logical_actions(tx: Tx) -> int:
    tin = sum(s for *_x, s in tx.tin)
    tout = sum(s for *_x, s in tx.tout)
    transparent = max(-(-tin // 150), -(-tout // 34))
    return transparent + max(tx.sapling_spends, tx.sapling_outputs) + len(tx.actions)


def zip317_fee(tx: Tx, network: str = "main") -> tuple[int, int]:
    """(conventional fee, pre-reduction fee): marginal fee x max(2, logical actions).

    The conventional fee uses 1000 zat per action once ZIP 2009 applies (from the reduction height,
    read from the transaction's expiry height; regtest: always), else 5000. The second value is the
    5000-zat rule, which some wallets still pay after the reduction."""
    n = max(2, logical_actions(tx))
    h = FEE_REDUCTION_HEIGHT.get(network, 0)
    reduced = tx.expiry_height == 0 or tx.expiry_height - 40 >= h
    return (1000 if reduced else 5000) * n, 5000 * n


# ---------------------------------------------------------------- the check


@dataclass
class Finding:
    code: str
    payment: int | None = None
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
class Report:
    verdict: str = MISMATCH
    reasons: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    outputs: list = field(default_factory=list)
    fee_zat: int | None = None
    zip317_fee_zat: int | None = None
    tx: dict = field(default_factory=dict)

    @property
    def matched(self) -> bool:
        return self.verdict == MATCH

    @property
    def codes(self) -> list[str]:
        return [r.code for r in self.reasons]

    def to_json(self) -> dict:
        return {"verdict": self.verdict, "reasons": [r.to_json() for r in self.reasons],
                "warnings": [w.to_json() for w in self.warnings], "outputs": self.outputs,
                "fee_zat": self.fee_zat, "zip317_fee_zat": self.zip317_fee_zat, "tx": self.tx}

    def format(self) -> str:
        lines = [self.verdict]
        lines += ["  mismatch: " + r.line() for r in self.reasons]
        lines += ["  warn: " + w.line() for w in self.warnings]
        for o in self.outputs:
            memo = f", memo {o['memo_text']!r}" if o.get("memo_text") else ""
            val = "?" if o["value_zat"] is None else _zec(o["value_zat"])
            lines.append(f"  output {o['n']} ({o['pool']}): {val} ZEC to {o['address'] or 'unknown'}{memo} -> {o['role']}")
        if self.fee_zat is not None:
            lines.append(f"  fee: {_zec(self.fee_zat)} ZEC (ZIP 317: {_zec(self.zip317_fee_zat)} ZEC)")
        return "\n".join(lines)


def _zec(zat: int) -> str:
    sign = "-" if zat < 0 else ""
    whole, frac = divmod(abs(zat), 100_000_000)
    f = f"{frac:08d}".rstrip("0")
    return f"{sign}{whole}.{f}" if f else f"{sign}{whole}"


def _memo_text(memo: bytes) -> str | None:
    if not memo or memo[0] > 0xF4:
        return None
    try:
        return memo.rstrip(b"\x00").decode("utf-8")
    except UnicodeDecodeError:
        return None


def _receivers(address: str) -> frozenset:
    from .guard import receivers

    return receivers(address)


_UA_HRP = {"main": "u", "test": "utest", "regtest": "uregtest"}


def _display(kind: str, raw: bytes, network: str) -> str:
    if kind in ("p2pkh", "p2sh"):
        return encode_transparent(kind, network, raw)
    if kind == "sapling":
        return encode_sapling(network, raw)
    return encode_unified(_UA_HRP[network], {TC_ORCHARD: raw})  # an Orchard-only UA with this receiver


def _open_action(a: Action, keys: ViewingKeys) -> dict:
    """Open one Orchard/Ironwood action with the payer's keys.

    Incoming keys first: an output the internal IVK opens is change to this wallet (how librustzcash wallets
    send change: no OVK, only the internal address can read it); the external IVK opens payments to the
    wallet's own addresses. Then the OVKs, which open what the wallet sent to others. A note opened with an
    OVK is checked against the incoming keys too, so "change" is never taken on the word of the ciphertext."""
    out = {"pool": a.pool, "rcv": None, "value": None, "memo": None, "key": None}
    tries = (("internal IVK", lambda: open_with_ivk(keys.orchard_ivk_internal, a.nullifier, a.cmx, a.epk, a.enc)),
             ("external IVK", lambda: open_with_ivk(keys.orchard_ivk, a.nullifier, a.cmx, a.epk, a.enc)),
             ("external OVK", lambda: open_with_ovk(keys.orchard_ovk, a.cv, a.nullifier, a.cmx, a.epk, a.enc, a.out)),
             ("internal OVK", lambda: open_with_ovk(keys.orchard_ovk_internal, a.cv, a.nullifier, a.cmx, a.epk, a.enc, a.out)))
    for name, fn in tries:
        got = fn()
        if got is None:
            continue
        out.update(rcv=("orchard", got.recipient), value=got.value, memo=got.memo, key=name)
        if not (got.epk_ok and got.cmx_ok):
            out["note_ok"] = False
            out["note_detail"] = "the note commitment (cmx) does not commit to this note" if not got.cmx_ok else \
                "the ephemeral key does not match the note's rseed"
            return out
        out["note_ok"] = True
        if name.endswith("IVK"):
            out["own"] = name.split()[0]
        else:
            g_d = diversify_hash(got.recipient[:11])
            for scope, ivk in (("internal", keys.orchard_ivk_internal), ("external", keys.orchard_ivk)):
                if point_encode(point_mul(ivk, g_d)) == got.recipient[11:]:
                    out["own"] = scope
        return out
    return out


def open_sapling(o: SaplingOutput, keys: ViewingKeys) -> dict:
    """Open one Sapling output with the payer's keys: the external IVK (a payment to the wallet's own address),
    then the external OVK (what the wallet sent to others). A note opened with the OVK is checked against the IVK."""
    out = {"pool": "sapling", "rcv": None, "value": None, "memo": None, "key": None}
    tries = []
    if keys.sapling_ivk is not None:
        tries.append(("external IVK", lambda: _sap.open_with_ivk(keys.sapling_ivk, o.cmu, o.epk, o.enc)))
    if keys.sapling_ovk is not None:
        tries.append(("external OVK", lambda: _sap.open_with_ovk(keys.sapling_ovk, o.cv, o.cmu, o.epk, o.enc, o.out)))
    for name, fn in tries:
        got = fn()
        if got is None:
            continue
        out.update(rcv=("sapling", got.recipient), value=got.value, memo=got.memo, key=name)
        if not (got.epk_ok and got.cmx_ok):
            out["note_ok"] = False
            out["note_detail"] = "the note commitment (cmu) does not commit to this note" if not got.cmx_ok else \
                "the ephemeral key does not match the note's rseed"
            return out
        out["note_ok"] = True
        if name.endswith("IVK") or _sap.owns(keys.sapling_ivk, got.recipient):
            out["own"] = "external"
        return out
    return out


def check_transaction(tx_hex: str, uri: str, ufvk: str, *, spent_zat: int | None = None,
                      transparent_in_zat: int | None = None, own_addresses: tuple[str, ...] = (),
                      max_fee_zat: int | None = None) -> Report:
    """MATCH or MISMATCH for a built, not yet broadcast transaction against a ZIP 321 request.

    ``spent_zat``: total value of the shielded notes the transaction spends (the wallet knows it);
    with it, outputs no key opens can be proven to be zero-value padding.
    ``transparent_in_zat``: total value of the transparent inputs, needed when there are any.
    ``own_addresses``: the owner's own addresses; outputs to them count as change.
    ``max_fee_zat``: accept a fee up to this instead of the ZIP 317 conventional fee.
    Fails closed: anything that cannot be read is a MISMATCH."""
    rep = Report()
    try:
        return _check(rep, tx_hex, uri, ufvk, spent_zat, transparent_in_zat, own_addresses, max_fee_zat)
    except Exception as exc:  # fail closed
        rep.verdict = MISMATCH
        rep.reasons.append(Finding("INVALID_TX", None, f"{type(exc).__name__}: {exc}"))
        return rep


def _check(rep: Report, tx_hex, uri, ufvk, spent_zat, transparent_in_zat, own_addresses, max_fee_zat) -> Report:
    deny, warn = rep.reasons, rep.warnings
    try:
        keys = parse_ufvk(ufvk)
    except (ValueError, Zip321Error) as exc:
        deny.append(Finding("INVALID_KEY", None, str(exc)))
        return rep
    if keys.orchard_ovk is None and keys.sapling_ovk is None:
        deny.append(Finding("INVALID_KEY", None, "the UFVK has no Orchard or Sapling key"))
        return rep
    net = keys.network
    try:
        req = parse(uri.strip(), network=net)
    except Zip321Error as exc:
        code = "WRONG_NETWORK" if exc.code in ("NETWORK_MISMATCH", "MIXED_NETWORKS") else "INVALID_URI"
        deny.append(Finding(code, None, exc.code + (f": {exc.detail}" if exc.detail else "")))
        return rep
    try:
        raw = bytes.fromhex("".join(tx_hex.split()))
        tx = parse_tx(raw)
    except (ValueError, TxFormatError) as exc:
        deny.append(Finding("INVALID_TX", None, str(exc)))
        return rep
    rep.tx = {"version": tx.version, "version_group_id": f"0x{tx.group_id:08x}", "consensus_branch_id": f"0x{tx.branch_id:08x}",
              "expiry_height": tx.expiry_height, "lock_time": tx.lock_time, "transparent_inputs": len(tx.tin),
              "transparent_outputs": len(tx.tout), "sapling_spends": tx.sapling_spends, "sapling_outputs": tx.sapling_outputs,
              "orchard_actions": sum(a.pool == "orchard" for a in tx.actions),
              "ironwood_actions": sum(a.pool == "ironwood" for a in tx.actions),
              "value_balance_zat": dict(tx.value_balance), "signed": tx.signed, "size": len(raw)}

    # every output, as (pool, receiver kind, raw receiver, value, memo, opened by)
    outs = []
    for value, script, _s in tx.tout:
        rcv = script_receiver(script)
        outs.append({"pool": "transparent", "rcv": rcv, "value": value, "memo": None, "key": "public" if rcv else None,
                     "script": script.hex()})
    for so in tx.sapling_outs:
        outs.append(open_sapling(so, keys))
    for a in tx.actions:
        outs.append(_open_action(a, keys) if keys.orchard_ivk is not None else
                    {"pool": a.pool, "rcv": None, "value": None, "memo": None, "key": None})
    for i, o in enumerate(outs):
        if o.get("note_ok") is False:
            deny.append(Finding("NOTE_MISMATCH", None, f"output {i}: {o['note_detail']}"))

    own = set()
    for addr in own_addresses:
        own |= _receivers(addr)

    role: dict[int, str] = {}
    for n, p in enumerate(req.payments, 1):
        want = _receivers(p.address)
        cands = [i for i, o in enumerate(outs) if i not in role and o["rcv"] in want and o.get("note_ok") is not False]
        if not cands:
            deny.append(Finding("RECIPIENT_MISSING", n, p.address[:14] + "..." + p.address[-6:]))
            continue
        exact = [i for i in cands if p.amount_zat is None or outs[i]["value"] == p.amount_zat]
        i = exact[0] if exact else cands[0]
        role[i] = f"payment {n}"
        o = outs[i]
        if p.amount_zat is None:
            warn.append(Finding("AMOUNT_NOT_IN_REQUEST", n, f"the transaction pays {_zec(o['value'])} ZEC"))
        elif o["value"] != p.amount_zat:
            deny.append(Finding("AMOUNT_MISMATCH", n, f"request {_zec(p.amount_zat)} ZEC, transaction {_zec(o['value'])} ZEC"))
        if o["memo"] is not None:
            if p.memo is not None:
                if o["memo"] != p.memo.ljust(MEMO_SIZE, b"\x00"):
                    got_t = _memo_text(o["memo"])
                    deny.append(Finding("MEMO_MISMATCH", n, f"request {p.memo[:40]!r}, transaction "
                                        + (repr(got_t[:40]) if got_t is not None else o["memo"][:8].hex() + "...")))
            elif o["memo"] != b"\xf6".ljust(MEMO_SIZE, b"\x00"):
                warn.append(Finding("MEMO_ADDED", n, repr(_memo_text(o["memo"]))[:60]))
        order = {"orchard": 0, "sapling": 1, "p2pkh": 2, "p2sh": 2}
        best = min((order.get(k, 3) for k, _ in want), default=3)
        if order.get(o["rcv"][0], 3) > best:
            warn.append(Finding("POOL_DOWNGRADE", n, f"paid to the {o['rcv'][0]} receiver"))
        for j in cands:
            if j not in role:
                role[j] = f"duplicate of payment {n}"
                deny.append(Finding("DUPLICATE_OUTPUT", n, f"output {j} also pays this recipient"))

    unreadable = []
    for i, o in enumerate(outs):
        if i in role:
            continue
        if o.get("note_ok") is False:
            role[i] = "rejected (ciphertext does not match the note commitment)"
            unreadable.append(i)
        elif o.get("own") == "internal":
            role[i] = "change (this wallet's internal address)"
        elif o.get("own") == "external":
            role[i] = "to this wallet's own address"
        elif o["rcv"] is not None and o["rcv"] in own:
            role[i] = "change (own address)"
        elif o["key"] is not None:
            role[i] = "extra"
            who = _display(*o["rcv"], net) if o["rcv"] else "script " + o.get("script", "")[:20]
            deny.append(Finding("EXTRA_OUTPUT", None, f"{_zec(o['value'])} ZEC to {who[:14]}...{who[-6:]}"))
        elif o["pool"] == "transparent":
            role[i] = "extra"
            deny.append(Finding("EXTRA_OUTPUT", None, f"{_zec(o['value'])} ZEC to a non-standard script"))
        else:
            role[i] = "unreadable"
            unreadable.append(i)

    # value: fee from the balances, hidden value from the spent notes
    t_out = sum(v for v, *_x in tx.tout)
    if tx.tin and transparent_in_zat is None:
        deny.append(Finding("FEE_UNKNOWN", None, f"{len(tx.tin)} transparent input(s); pass their total value"))
    else:
        fee = (transparent_in_zat or 0) - t_out + tx.shielded_balance
        conv, legacy = zip317_fee(tx, net)
        rep.fee_zat, rep.zip317_fee_zat = fee, conv
        cap = max_fee_zat if max_fee_zat is not None else max(conv, legacy)
        if fee < 0:
            deny.append(Finding("NEGATIVE_FEE", None, _zec(fee)))
        elif fee > cap:
            deny.append(Finding("FEE_TOO_HIGH", None, f"{_zec(fee)} ZEC > {_zec(cap)} ZEC"))
        elif fee > conv:
            warn.append(Finding("FEE_ABOVE_CONVENTIONAL", None, f"{_zec(fee)} ZEC, ZIP 317 asks {_zec(conv)} ZEC "
                                f"({logical_actions(tx)} logical actions x {conv // max(2, logical_actions(tx))} zat)"))
        elif fee < conv:
            warn.append(Finding("FEE_BELOW_ZIP317", None, f"{_zec(fee)} ZEC < {_zec(conv)} ZEC"))
    readable_shielded = sum(o["value"] for i, o in enumerate(outs)
                            if o["pool"] != "transparent" and o["value"] is not None and i not in unreadable)
    if spent_zat is not None:
        hidden = spent_zat - tx.shielded_balance - readable_shielded
        if hidden > 0:
            deny.append(Finding("HIDDEN_VALUE", None, f"{_zec(hidden)} ZEC in {len(unreadable)} output(s) no key opens"))
        elif hidden < 0:
            deny.append(Finding("SPENT_MISMATCH", None, f"spent {_zec(spent_zat)} ZEC, the outputs need {_zec(spent_zat - hidden)} ZEC"))
        elif unreadable:
            warn.append(Finding("PADDING_OUTPUTS", None, f"{len(unreadable)} output(s)"))
            for i in unreadable:
                role[i] = "padding (0, proven by the balance)"
    elif unreadable:
        pools = sorted({outs[i]["pool"] for i in unreadable})
        deny.append(Finding("UNREADABLE_OUTPUT", None, f"{len(unreadable)} {'/'.join(pools)} output(s); give the spent "
                            "note total to prove they carry nothing"))


    paid = {f"payment {n}": p.address for n, p in enumerate(req.payments, 1)}
    for i, o in enumerate(outs):
        rcv = o["rcv"]
        addr = paid.get(role.get(i)) or (_display(*rcv, net) if rcv else None)
        rep.outputs.append({"n": i, "pool": o["pool"], "value_zat": o["value"], "address": addr,
                            "memo_text": _memo_text(o["memo"]) if o["memo"] is not None else None,
                            "memo_hex": o["memo"].rstrip(b"\x00").hex() if o["memo"] is not None else None,
                            "opened_with": o["key"], "note_commitment_checked": o.get("note_ok"), "role": role.get(i)})
    rep.verdict = MISMATCH if deny else MATCH
    return rep


__all__ = ["MATCH", "MISMATCH", "REASONS", "WARNINGS", "Report", "Tx", "TxFormatError", "ViewingKeys", "aead_decrypt",
           "aead_encrypt", "check_transaction", "parse_tx", "parse_ufvk", "point_decode", "point_encode", "point_mul",
           "logical_actions", "open_with_ivk", "open_with_ovk", "zip317_fee"]
