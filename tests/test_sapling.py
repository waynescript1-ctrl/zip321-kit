"""Sapling outputs: the official zcash-test-vectors, then refund-check and txcheck on a Sapling refund.

The Sapling addresses are the ones real zecd wallets gave (z_getaddressforaccount 0 ["sapling"]); the keys are the
public viewing keys in docs/live. The transactions are built here (Sapling outputs encrypted to those addresses),
because a new Sapling output cannot be made on testnet from the wallets of this machine (see
docs/runs/refund-check-sapling-2026-12-20.txt).
"""

import hashlib
import json
import struct
from pathlib import Path

import pytest

from zip321 import sapling as s
from zip321.address import encode_sapling
from zip321.guard import receivers
from zip321.refund import NOT_FOUND, REFUNDED, WRONG_ADDRESS, RefundInputError, check_refund
from zip321.txcheck import MATCH, MISMATCH, aead_encrypt, check_transaction, parse_tx, parse_ufvk
from zip321.uri import Payment, build

ROOT = Path(__file__).resolve().parents[1]
TV = json.loads((ROOT / "tests" / "data" / "sapling-vectors.json").read_text(encoding="utf-8"))
LIVE = ROOT / "docs" / "live"
KIT = (LIVE / "kitrecv.ufvk.txt").read_text().strip()  # the customer here
PROVIDER = (LIVE / "refund-provider.ufvk.txt").read_text().strip()
OTHER = (LIVE / "refund-customer.ufvk.txt").read_text().strip()
KIT_SAPLING = "ztestsapling1re49vj8wl0v766zc3dy9wqpk7889fxm0lrkvqcwc8hna7jm3rvhqqq8umr3nnexdwmm5yj3pckp"  # from its wallet


def rows(name):
    head = [c.strip() for c in TV[name][1][0].split(",")]
    for row in TV[name][2:]:
        yield {k: bytes.fromhex(v) if isinstance(v, str) else v for k, v in zip(head, row)}


def test_key_components_vectors():
    n = 0
    for v in rows("key_components"):
        keys = s.sapling_keys(v["ak"] + v["nk"] + v["ovk"] + bytes(32))
        assert keys.ivk.to_bytes(32, "little") == v["ivk"]
        g_d = s.diversify_hash(v["default_d"])
        pk_d = s.point_mul(keys.ivk, g_d)
        assert s.point_encode(pk_d) == v["default_pk_d"]
        assert s.owns(keys.ivk, v["default_d"] + v["default_pk_d"])
        assert s.note_cmu(g_d, pk_d, v["note_v"], int.from_bytes(v["note_r"], "little")) == v["note_cmu"]
        n += 1
    assert n == 10


def test_note_encryption_vectors():
    n = 0
    for v in rows("note_encryption"):
        ivk = int.from_bytes(v["ivk"], "little")
        got = s.open_with_ivk(ivk, v["cmu"], v["epk"], v["c_enc"])
        assert got.value == v["v"] and got.memo == v["memo"] and got.cmx_ok and got.epk_ok
        assert got.recipient == v["default_d"] + v["default_pk_d"]
        sent = s.open_with_ovk(v["ovk"], v["cv"], v["cmu"], v["epk"], v["c_enc"], v["c_out"])
        assert sent.value == v["v"] and sent.recipient == got.recipient and sent.cmx_ok and sent.epk_ok
        assert s.open_with_ivk(ivk ^ 1, v["cmu"], v["epk"], v["c_enc"]) is None
        bad_cmu = bytes([v["cmu"][0] ^ 1]) + v["cmu"][1:]
        assert s.open_with_ivk(ivk, bad_cmu, v["epk"], v["c_enc"]).cmx_ok is False
        n += 1
    assert n == 10


def test_point_encoding_round_trip_and_rejects():
    g = s.find_group_hash(b"Zcash_PH", b"r")
    assert s.point_decode(s.point_encode(g)) == g
    assert s.point_mul(s.R, g) == s.IDENTITY
    assert s.point_decode(b"\xff" * 32) is None and s.point_decode(b"\x00" * 31) is None


# ---------------------------------------------------------------- a Sapling refund, built here

def sapling_receiver(ufvk: str, tag: bytes) -> bytes:
    """A receiver of the key's Sapling ivk with some valid diversifier (not FF1-derived: fine for trial decryption)."""
    ivk = parse_ufvk(ufvk).sapling_ivk
    for i in range(256):
        d = hashlib.blake2b(tag + bytes([i]), digest_size=11).digest()
        g_d = s.diversify_hash(d)
        if g_d is not None:
            return d + s.point_encode(s.point_mul(ivk, g_d))
    raise AssertionError


def sapling_output(receiver: bytes, value: int, memo: bytes, ovk: bytes, seed: bytes) -> bytes:
    d, pk_d = receiver[:11], s.point_decode(receiver[11:])
    g_d = s.diversify_hash(d)
    rseed = hashlib.blake2b(seed, digest_size=32).digest()
    esk = s._to_scalar(s._prf_expand(rseed, b"\x05"))
    rcm = s._to_scalar(s._prf_expand(rseed, b"\x04"))
    epk = s.point_encode(s.point_mul(esk, g_d))
    cmu = s.note_cmu(g_d, pk_d, value, rcm)
    key = s._kdf(s.point_mul(8 * esk, pk_d), epk)
    enc = aead_encrypt(key, bytes([2]) + d + struct.pack("<Q", value) + rseed + memo.ljust(512, b"\x00"))
    cv = hashlib.blake2b(b"cv" + seed, digest_size=32).digest()
    ock = hashlib.blake2b(ovk + cv + cmu + epk, digest_size=32, person=b"Zcash_Derive_ock").digest()
    out = aead_encrypt(ock, s.point_encode(pk_d) + esk.to_bytes(32, "little"))
    return cv + cmu + epk + enc + out


def v5_tx(outputs: list[bytes], balance: int, tin_zat: bool = True) -> str:
    b = struct.pack("<IIIII", 0x80000005, 0x26A7270A, 0xC2D6D0B4, 0, 0)
    if tin_zat:
        b += b"\x01" + bytes(32) + b"\x00\x00\x00\x00" + b"\x00" + b"\xff\xff\xff\xff"  # one transparent input
    else:
        b += b"\x00"
    b += b"\x00"  # no transparent outputs
    b += b"\x00" + bytes([len(outputs)]) + b"".join(outputs)
    b += struct.pack("<q", balance)
    b += bytes([7]) * (192 * len(outputs)) + bytes([9]) * 64  # proofs, binding signature
    b += b"\x00"  # no Orchard
    return b.hex()


PROV = parse_ufvk(PROVIDER)
MEMO = b"refund R-5 sapling"
URI = build(Payment(address=KIT_SAPLING, amount_zat=30000, memo=MEMO), network="test")
KIT_RCV = [r for k, r in receivers(KIT_SAPLING) if k == "sapling"][0]
STRANGER = sapling_receiver(OTHER, b"stranger")


def refund_tx(receiver=KIT_RCV, value=30000, memo=MEMO, tamper=False):
    o = sapling_output(receiver, value, memo, PROV.sapling_ovk, b"one")
    change = sapling_output(sapling_receiver(PROVIDER, b"change"), 5000, b"", PROV.sapling_ovk, b"two")
    if tamper:
        o = o[:32] + bytes([o[32] ^ 1]) + o[33:]
    return v5_tx([o, change], -(value + 5000))


def test_the_wallet_address_is_owned_by_the_key():
    assert s.owns(parse_ufvk(KIT).sapling_ivk, KIT_RCV)
    assert not s.owns(parse_ufvk(OTHER).sapling_ivk, KIT_RCV)


def test_sapling_refund_is_read():
    tx = refund_tx()
    assert parse_tx(bytes.fromhex(tx)).sapling_outs
    rep = check_refund(URI, KIT, tx_hex=tx, confirmations=5)
    assert rep.verdict == REFUNDED and rep.received_zat == 30000
    out = rep.outputs[0]
    assert out["pool"] == "sapling" and out["opened_with"] == "customer Sapling IVK" and out["memo_text"] == "refund R-5 sapling"
    assert out["address"] == KIT_SAPLING
    assert [c for c, _ in rep.warnings] == ["UNREADABLE_OUTPUTS"]  # the provider's change, without its key
    with_provider = check_refund(URI, KIT, tx_hex=tx, confirmations=5, provider_ufvk=PROVIDER)
    assert with_provider.verdict == REFUNDED and with_provider.outputs[1]["role"] == "provider's change"


def test_sapling_short_wrong_and_tampered():
    assert check_refund(URI, KIT, tx_hex=refund_tx(value=20000), confirmations=5).verdict == "SHORT"
    wrong = refund_tx(receiver=STRANGER)
    assert check_refund(URI, KIT, tx_hex=wrong, confirmations=5).verdict == NOT_FOUND
    rep = check_refund(URI, KIT, tx_hex=wrong, confirmations=5, provider_ufvk=PROVIDER)
    assert rep.verdict == WRONG_ADDRESS and encode_sapling("test", STRANGER) in rep.reason
    rep = check_refund(URI, KIT, tx_hex=refund_tx(tamper=True), confirmations=5)
    assert rep.verdict == NOT_FOUND and ("NOTE_MISMATCH", "output 0") in rep.warnings


def test_a_key_that_does_not_own_the_sapling_address_is_refused():
    with pytest.raises(RefundInputError, match="Sapling receiver"):
        check_refund(URI, OTHER, tx_hex=refund_tx(), confirmations=5)


def test_txcheck_reads_sapling_with_the_payers_ovk():
    tx = refund_tx()
    rep = check_transaction(tx, URI, PROVIDER, transparent_in_zat=35000 + 2000)
    assert rep.verdict == MATCH, rep.format()
    assert [o["pool"] for o in rep.outputs] == ["sapling", "sapling"]
    assert rep.outputs[0]["opened_with"] == "external OVK" and rep.outputs[0]["role"] == "payment 1"
    rep = check_transaction(refund_tx(value=29000), URI, PROVIDER, transparent_in_zat=34000 + 2000)
    assert rep.verdict == MISMATCH and "AMOUNT_MISMATCH" in rep.codes
