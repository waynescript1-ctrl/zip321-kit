"""Sapling note decryption in pure Python: Jubjub, the Sapling key agreement and the note commitment.

What it does, as the protocol specification (sections 4.19, 5.4.1.7, 5.4.9.3, 5.4.5.3) and ZIP 212 say:

* ``sapling_keys``: from the Sapling item of a Unified Full Viewing Key (ak || nk || ovk || dk, ZIP 316)
  the incoming viewing key ivk = CRH^ivk(ak, nk) and the outgoing viewing key ovk;
* ``open_with_ivk``: trial decryption of a Sapling output by its recipient (KA.Agree(ivk, epk) = [8 ivk] epk);
* ``open_with_ovk``: recovery of an output by its sender (ock from ovk, cv, cmu, epk; then pk_d and esk);
* every opened note is recomputed: g_d = DiversifyHash(d), pk_d = [ivk] g_d (incoming), epk = [esk] g_d with esk
  from rseed (ZIP 212), and cmu = Extract_J(NoteCommit^Sapling_rcm(g_d, pk_d, v)), a windowed Pedersen commitment.
  A ciphertext cannot claim a value the chain's note commitment does not hold.

Not done: the internal (change) keys of ZIP 32, so Sapling change is unreadable; proofs and signatures.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache

# Jubjub: -u^2 + v^2 = 1 + d u^2 v^2 over the BLS12-381 scalar field
Q = 0x73EDA753299D7D483339D80809A1D80553BDA402FFFE5BFEFFFFFFFF00000001
R = 0x0E7DB4EA6533AFA906673B0101343B00A6682093CCC81082D0970E5ED6F72CB7  # order of the prime subgroup
D = (-10240 * pow(10241, -1, Q)) % Q
H_J = 8
URS = b"096b36a5804bfacef1691e173c366a47ff5ba84a44f26ddd7e8d9f79d5b42df0"
MEMO_SIZE = 512

_S, _T = 32, (Q - 1) >> 32  # Q - 1 = 2^32 * T
_Z = pow(7, _T, Q)  # 7 is a non-residue (the multiplicative generator of the field)


def _sqrt(a: int) -> int | None:
    """Tonelli-Shanks square root mod Q, or None."""
    a %= Q
    if a == 0:
        return 0
    if pow(a, (Q - 1) // 2, Q) != 1:
        return None
    m, c, t, r = _S, _Z, pow(a, _T, Q), pow(a, (_T + 1) // 2, Q)
    while t != 1:
        i, t2 = 0, t
        while t2 != 1:
            t2, i = t2 * t2 % Q, i + 1
        b = pow(c, 1 << (m - i - 1), Q)
        m, c, t, r = i, b * b % Q, t * b * b % Q, r * b % Q
    return r


# points are affine (u, v); the identity is (0, 1)
IDENTITY = (0, 1)


def _add(p1, p2):
    (u1, v1), (u2, v2) = p1, p2
    t = D * u1 * u2 * v1 * v2 % Q
    return ((u1 * v2 + v1 * u2) * pow(1 + t, -1, Q) % Q, (v1 * v2 + u1 * u2) * pow(1 - t, -1, Q) % Q)


def _ext_add(p, q):
    """Extended twisted Edwards coordinates, a = -1 (add-2008-hwcd-3)."""
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = (y1 - x1) * (y2 - x2) % Q
    b = (y1 + x1) * (y2 + x2) % Q
    c = t1 * 2 * D * t2 % Q
    d = z1 * 2 * z2 % Q
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % Q, g * h % Q, f * g % Q, e * h % Q)


def point_mul(k: int, pt):
    """[k] pt."""
    acc = (0, 1, 1, 0)
    base = (pt[0], pt[1], 1, pt[0] * pt[1] % Q)
    k %= R * H_J  # the full group order is h_J * r_J
    while k:
        if k & 1:
            acc = _ext_add(acc, base)
        base = _ext_add(base, base)
        k >>= 1
    x, y, z, _t = acc
    zi = pow(z, -1, Q)
    return (x * zi % Q, y * zi % Q)


def point_decode(b: bytes):
    """abst_J (with the canonical-encoding rule of ZIP 216), or None."""
    if len(b) != 32:
        return None
    n = int.from_bytes(b, "little")
    sign, v = n >> 255, n & ((1 << 255) - 1)
    if v >= Q:
        return None
    vv = v * v % Q
    u = _sqrt((1 - vv) * pow((-1 - D * vv) % Q, -1, Q))
    if u is None or (u == 0 and sign):
        return None
    if u & 1 != sign:
        u = Q - u
    return (u, v)


def point_encode(pt) -> bytes:
    """repr_J: v in 255 bits, the low bit of u on top."""
    return (pt[1] | ((pt[0] & 1) << 255)).to_bytes(32, "little")


def group_hash(person: bytes, msg: bytes):
    """GroupHash^J(D, M): None when the hash is not a point or lands in the small-order subgroup."""
    pt = point_decode(hashlib.blake2s(URS + msg, digest_size=32, person=person).digest())
    if pt is None:
        return None
    pt = point_mul(H_J, pt)
    return None if pt == IDENTITY else pt


@lru_cache(maxsize=None)
def find_group_hash(person: bytes, msg: bytes):
    for i in range(256):
        pt = group_hash(person, msg + bytes([i]))
        if pt is not None:
            return pt
    raise ValueError("no group hash")


@lru_cache(maxsize=4096)
def diversify_hash(d: bytes):
    """g_d, or None for an invalid diversifier."""
    return group_hash(b"Zcash_gd", d)


def _bits(value: int, n: int) -> list[int]:
    return [(value >> i) & 1 for i in range(n)]


def pedersen_hash_to_point(person: bytes, bits: list[int]):
    """PedersenHashToPoint: segments of 63 three-bit chunks, chunk j weighted (1 - 2 s2)(1 + s0 + 2 s1) 2^(4(j-1))."""
    bits = bits + [0] * (-len(bits) % 3)
    acc = IDENTITY
    seg = 189
    for i in range(0, len(bits), seg):
        chunk = bits[i:i + seg]
        total = 0
        for j in range(0, len(chunk), 3):
            s0, s1, s2 = chunk[j:j + 3]
            total += (1 - 2 * s2) * (1 + s0 + 2 * s1) << (4 * (j // 3))
        gen = find_group_hash(person, (i // seg).to_bytes(4, "little"))
        acc = _add(acc, point_mul(total % R, gen))
    return acc


def note_cmu(g_d, pk_d, value: int, rcm: int) -> bytes:
    """cmu = Extract_J(WindowedPedersenCommit_rcm([1]^6 || I2LEBSP_64(v) || repr(g_d) || repr(pk_d)))."""
    bits = [1] * 6 + _bits(value, 64) + _bits(int.from_bytes(point_encode(g_d), "little"), 256) \
        + _bits(int.from_bytes(point_encode(pk_d), "little"), 256)
    pt = _add(pedersen_hash_to_point(b"Zcash_PH", bits), point_mul(rcm, find_group_hash(b"Zcash_PH", b"r")))
    return pt[0].to_bytes(32, "little")


def _prf_expand(sk: bytes, t: bytes) -> bytes:
    return hashlib.blake2b(sk + t, digest_size=64, person=b"Zcash_ExpandSeed").digest()


def _to_scalar(b: bytes) -> int:
    return int.from_bytes(b, "little") % R


@dataclass(frozen=True)
class SaplingKeys:
    ivk: int
    ovk: bytes
    ak: bytes
    nk: bytes
    dk: bytes


def sapling_keys(item: bytes) -> SaplingKeys:
    """The Sapling item of a UFVK (ZIP 316): ak || nk || ovk || dk, 128 bytes."""
    if len(item) != 128:
        raise ValueError("Sapling key is not 128 bytes")
    ak, nk, ovk, dk = item[:32], item[32:64], item[64:96], item[96:]
    if point_decode(ak) is None or point_decode(nk) is None:
        raise ValueError("the Sapling key is not a valid full viewing key")
    ivk = int.from_bytes(hashlib.blake2s(ak + nk, digest_size=32, person=b"Zcashivk").digest(), "little") & ((1 << 251) - 1)
    if ivk == 0:
        raise ValueError("the Sapling key gives ivk = 0")
    return SaplingKeys(ivk, ovk, ak, nk, dk)


def owns(ivk: int, receiver: bytes) -> bool:
    """A Sapling receiver d || pk_d belongs to ivk when pk_d = [ivk] g_d."""
    g_d = diversify_hash(receiver[:11])
    return g_d is not None and point_encode(point_mul(ivk, g_d)) == receiver[11:]


@dataclass
class Opened:
    recipient: bytes  # 43 bytes, d || pk_d: the Sapling receiver
    value: int
    memo: bytes  # 512 bytes
    lead_byte: int
    epk_ok: bool  # epk = [esk] g_d with esk from rseed (ZIP 212)
    cmx_ok: bool  # the output's cmu commits to exactly this note (named as for Orchard)


def _check_note(np: bytes, pk_d, cmu: bytes, epk: bytes, esk: int | None) -> Opened | None:
    lead, d, value, rseed = np[0], np[1:12], int.from_bytes(np[12:20], "little"), np[20:52]
    if lead not in (0x01, 0x02):
        return None
    g_d = diversify_hash(d)
    if g_d is None:
        return None
    if pk_d is None:
        return None
    if lead == 0x02:
        rcm = _to_scalar(_prf_expand(rseed, b"\x04"))
        esk_r = _to_scalar(_prf_expand(rseed, b"\x05"))
        epk_ok = (esk is None or esk == esk_r) and point_encode(point_mul(esk_r, g_d)) == epk
    else:  # before ZIP 212: rcm is the field itself, esk is not derivable from the note
        rcm = int.from_bytes(rseed, "little")
        epk_ok = esk is None or point_encode(point_mul(esk, g_d)) == epk
    return Opened(d + point_encode(pk_d), value, np[52:52 + MEMO_SIZE], lead, epk_ok,
                  note_cmu(g_d, pk_d, value, rcm) == cmu)


def _kdf(shared, epk: bytes) -> bytes:
    return hashlib.blake2b(point_encode(shared) + epk, digest_size=32, person=b"Zcash_SaplingKDF").digest()


def open_with_ivk(ivk: int, cmu: bytes, epk: bytes, enc: bytes) -> Opened | None:
    """Open a Sapling output as its recipient (trial decryption)."""
    from .txcheck import aead_decrypt

    epk_pt = point_decode(epk)
    if epk_pt is None:
        return None
    np = aead_decrypt(_kdf(point_mul(H_J * ivk, epk_pt), epk), enc)
    if np is None:
        return None
    g_d = diversify_hash(np[1:12])
    return _check_note(np, None if g_d is None else point_mul(ivk, g_d), cmu, epk, None)


def open_with_ovk(ovk: bytes, cv: bytes, cmu: bytes, epk: bytes, enc: bytes, out: bytes) -> Opened | None:
    """Open a Sapling output as its sender, with an outgoing viewing key."""
    from .txcheck import aead_decrypt

    ock = hashlib.blake2b(ovk + cv + cmu + epk, digest_size=32, person=b"Zcash_Derive_ock").digest()
    op = aead_decrypt(ock, out)
    if op is None:
        return None
    pk_d, esk = point_decode(op[:32]), int.from_bytes(op[32:], "little")
    if pk_d is None or esk >= R:
        return None
    np = aead_decrypt(_kdf(point_mul(H_J * esk, pk_d), epk), enc)
    if np is None:
        return None
    return _check_note(np, pk_d, cmu, epk, esk)


__all__ = ["Opened", "SaplingKeys", "diversify_hash", "note_cmu", "open_with_ivk", "open_with_ovk", "owns",
           "point_decode", "point_encode", "point_mul", "sapling_keys"]
