"""Build the synthetic vectors of tests/data/txcheck-vectors.json.

Each vector is a raw transaction in the real v5/v6 wire format, a payment request and the payer's
viewing key, plus the verdict ``zip321 txcheck`` must give. The Orchard/Ironwood outputs are
encrypted exactly as a wallet does (note plaintext under KDF([esk] pk_d, epk), pk_d || esk under the
outgoing cipher key of the OVK), so a vector exercises the same decryption path as a live
transaction. What is synthetic: value commitments, note commitments, ephemeral keys, proofs and
signatures are random bytes (txcheck does not verify them; see docs/TXCHECK.md).

The live transactions (built by zcash-devtool on testnet) are added by hand from the run log.

    python tools/make_txcheck_vectors.py          # rewrite the synthetic vectors
    python tools/make_txcheck_vectors.py OUT.json # write them elsewhere (the tests do), the tracked file untouched
"""

from __future__ import annotations

import base64
import hashlib
import json
import random
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zip321.address import TC_ORCHARD, encode_transparent, encode_unified  # noqa: E402
from zip321.address import _write_compactsize as cs  # noqa: E402
from zip321.txcheck import (P, Q, _prf_expand, _sqrt, _to_scalar, aead_encrypt, diversify_hash, note_cmx,  # noqa: E402
                            parse_ufvk, point_decode, point_encode, point_mul)

OUT = ROOT / "tests" / "data" / "txcheck-vectors.json"
rng = random.Random(321)


def rb(n: int) -> bytes:
    return bytes(rng.getrandbits(8) for _ in range(n))


def base_point():
    x = 1
    while True:
        y = _sqrt(x ** 3 + 5)
        if y is not None:
            return (x, y)
        x += 1


G = base_point()


def scalar() -> int:
    return rng.randrange(1, Q)


def make_ufvk() -> tuple[str, bytes, bytes, int]:
    ak, nk, rivk = point_encode(point_mul(scalar(), G)), (rng.randrange(P)).to_bytes(32, "little"), scalar().to_bytes(32, "little")
    ufvk = encode_unified("uviewtest", {TC_ORCHARD: ak + nk + rivk})
    keys = parse_ufvk(ufvk)
    return ufvk, keys.orchard_ovk, keys.orchard_ovk_internal, keys.orchard_ivk_internal


def make_receiver(ivk: int | None = None) -> bytes:
    """An Orchard receiver d || pk_d, with pk_d = [ivk] g_d (a random ivk unless given)."""
    d = rb(11)
    return d + point_encode(point_mul(ivk or scalar(), diversify_hash(d)))


def ua(raw43: bytes, hrp: str = "utest") -> str:
    return encode_unified(hrp, {TC_ORCHARD: raw43})


def action(ovk: bytes | None, recipient: bytes, value: int, memo: bytes | None, lead: int = 3, fake_cmx: bool = False) -> bytes:
    """One action whose output is a real note: epk = [esk] g_d, cmx = NoteCommit, both ciphertexts as a wallet makes them.
    ovk None: the out_ciphertext is sealed with a random key, as wallets do for change and padding."""
    d, pk_d_b = recipient[:11], recipient[11:]
    pk_d, g_d = point_decode(pk_d_b), diversify_hash(d)
    nf, rseed = rng.randrange(P).to_bytes(32, "little"), rb(32)
    esk = _to_scalar(_prf_expand(rseed, b"\x04" + nf))
    epk = point_encode(point_mul(esk, g_d))
    cmx = rb(32) if fake_cmx else note_cmx(g_d, pk_d, value, nf, rseed, lead)
    cv = rb(32)
    memo_b = b"\xf6" if memo is None else memo
    np = bytes([lead]) + d + struct.pack("<Q", value) + rseed + memo_b.ljust(512, b"\x00")
    key = hashlib.blake2b(point_encode(point_mul(esk, pk_d)) + epk, digest_size=32, person=b"Zcash_OrchardKDF").digest()
    enc = aead_encrypt(key, np)
    ock = rb(32) if ovk is None else hashlib.blake2b(ovk + cv + cmx + epk, digest_size=32, person=b"Zcash_Orchardock").digest()
    out = aead_encrypt(ock, pk_d_b + esk.to_bytes(32, "little"))
    return cv + nf + rb(32) + cmx + epk + enc + out


def bundle(actions: list[bytes], value_balance: int) -> bytes:
    if not actions:
        return b"\x00"
    n = len(actions)
    return (cs(n) + b"".join(actions) + b"\x03" + struct.pack("<q", value_balance) + rb(32)
            + cs(96) + rb(96) + rb(64 * n) + rb(64))


def p2pkh(h160: bytes) -> bytes:
    return b"\x76\xa9\x14" + h160 + b"\x88\xac"


def tx(version: int, *, tin: list = (), tout: list = (), orchard: bytes = b"\x00", ironwood: bytes = b"\x00") -> str:
    group = {5: 0x26A7270A, 6: 0xD884B698}[version]
    branch = {5: 0xC8E71055, 6: 0x42E13092}[version]
    b = struct.pack("<IIIII", 0x80000000 | version, group, branch, 0, 4_770_000)
    b += cs(len(tin))
    for prev, idx, script in tin:
        b += prev + struct.pack("<I", idx) + cs(len(script)) + script + b"\xff\xff\xff\xff"
    b += cs(len(tout))
    for value, script in tout:
        b += struct.pack("<q", value) + cs(len(script)) + script
    b += b"\x00\x00"  # no Sapling spends or outputs
    b += orchard
    if version == 6:
        b += ironwood
    return b.hex()


def b64(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def main() -> None:
    ufvk, ovk, ovk_int, ivk_int = make_ufvk()
    shop, attacker, change_to = make_receiver(), make_receiver(), make_receiver(ivk_int)
    shop_ua, att_ua = ua(shop), ua(attacker)
    memo = "invoice 1042"
    uri = f"zcash:{shop_ua}?amount=0.001&memo={b64(memo)}"
    m = memo.encode()
    spent, pay, fee = 1_000_000, 100_000, 10_000
    change = spent - pay - fee
    t_h160 = rb(20)
    t_addr = encode_transparent("p2pkh", "test", t_h160)

    V = []

    def add(id_, why, tx_hex, uri_, verdict, codes, **opts):
        V.append({"id": id_, "why": why, "uri": uri_, "ufvk": ufvk, "tx": tx_hex, "options": opts,
                  "verdict": verdict, "reasons": sorted(set(codes))})

    good = [action(ovk, shop, pay, m), action(None, change_to, change, None)]
    add("match-ironwood", "payment and change, both opened (external and internal OVK), ZIP 317 fee",
        tx(6, ironwood=bundle(good, fee)), uri, "MATCH", [])
    add("match-with-spent", "same transaction, with the spent note total: the balance closes exactly",
        tx(6, ironwood=bundle(good, fee)), uri, "MATCH", [], spent_zat=spent)
    add("match-orchard-v5", "a v5 transaction with an Orchard bundle (lead byte 0x02)",
        tx(5, orchard=bundle([action(ovk, shop, pay, m, 2), action(None, change_to, change, None, 2)], fee)), uri, "MATCH", [])
    add("wrong-address", "the wallet pays another address than the request names",
        tx(6, ironwood=bundle([action(ovk, attacker, pay, m), action(None, change_to, change, None)], fee)), uri,
        "MISMATCH", ["RECIPIENT_MISSING", "EXTRA_OUTPUT"])
    add("wrong-amount", "right address, 5x the amount",
        tx(6, ironwood=bundle([action(ovk, shop, 5 * pay, m), action(None, change_to, spent - 5 * pay - fee, None)], fee)), uri,
        "MISMATCH", ["AMOUNT_MISMATCH"])
    add("wrong-memo", "right address and amount, another memo (the payee cannot match the payment)",
        tx(6, ironwood=bundle([action(ovk, shop, pay, b"invoice 1043"), action(None, change_to, change, None)], fee)), uri,
        "MISMATCH", ["MEMO_MISMATCH"])
    add("no-memo", "the request has a memo, the transaction has none",
        tx(6, ironwood=bundle([action(ovk, shop, pay, None), action(None, change_to, change, None)], fee)), uri,
        "MISMATCH", ["MEMO_MISMATCH"])
    add("extra-output", "the payment is right, and a second output pays an address the request does not name",
        tx(6, ironwood=bundle([action(ovk, shop, pay, m), action(ovk, attacker, 50_000, None),
                               action(None, change_to, change - 50_000 - 5000, None)], fee + 5000)), uri,
        "MISMATCH", ["EXTRA_OUTPUT"])
    hidden = [action(ovk, shop, pay, m), action(None, attacker, 50_000, None), action(None, change_to, change - 50_000 - 5000, None)]
    add("hidden-output", "an extra output encrypted so the payer's keys cannot open it",
        tx(6, ironwood=bundle(hidden, fee + 5000)), uri, "MISMATCH", ["UNREADABLE_OUTPUT"])
    add("hidden-output-spent", "same, with the spent note total: the balance shows the hidden value",
        tx(6, ironwood=bundle(hidden, fee + 5000)), uri, "MISMATCH", ["HIDDEN_VALUE"], spent_zat=spent)
    pad = [action(ovk, shop, pay, m), action(None, change_to, change - 5000, None), action(None, make_receiver(), 0, None)]
    add("padding-unproven", "a zero-value padding output: without the spent total it cannot be told from a hidden payment",
        tx(6, ironwood=bundle(pad, fee + 5000)), uri, "MISMATCH", ["UNREADABLE_OUTPUT"])
    add("padding-proven", "same, with the spent note total: the balance proves the padding carries 0",
        tx(6, ironwood=bundle(pad, fee + 5000)), uri, "MATCH", [], spent_zat=spent)
    add("fee-too-high", "payment right, the change is short by 0.0049 ZEC that goes to the fee",
        tx(6, ironwood=bundle([action(ovk, shop, pay, m), action(None, change_to, change - 490_000, None)], fee + 490_000)), uri,
        "MISMATCH", ["FEE_TOO_HIGH"])
    add("fee-allowed-by-max", "the same high fee, accepted by an explicit maximum",
        tx(6, ironwood=bundle([action(ovk, shop, pay, m), action(None, change_to, change - 490_000, None)], fee + 490_000)), uri,
        "MATCH", [], max_fee_zat=500_000)
    tampered = bytearray(bytes.fromhex(tx(6, ironwood=bundle(good, fee))))
    tampered[25 + 1 + 32 * 5 + 100] ^= 1  # a bit of the payment's enc_ciphertext
    add("tampered-ciphertext", "one bit of the payment's ciphertext flipped: the AEAD tag fails, nothing is trusted",
        tampered.hex(), uri, "MISMATCH", ["RECIPIENT_MISSING", "UNREADABLE_OUTPUT"])
    add("truncated", "the transaction is cut short", tx(6, ironwood=bundle(good, fee))[:-200], uri, "MISMATCH", ["INVALID_TX"])
    add("wrong-network", "a mainnet request checked with a testnet viewing key",
        tx(6, ironwood=bundle(good, fee)), f"zcash:{ua(shop, 'u')}?amount=0.001", "MISMATCH", ["WRONG_NETWORK"])
    add("duplicate-payment", "the request is paid twice in one transaction",
        tx(6, ironwood=bundle([action(ovk, shop, pay, m), action(ovk, shop, pay, m), action(None, change_to, change - pay - 5000, None)], fee + 5000)),
        uri, "MISMATCH", ["DUPLICATE_OUTPUT"])
    add("change-sealed-with-internal-ovk", "change sealed with the internal OVK too (OvkPolicy::Custom): still proven by the internal IVK",
        tx(6, ironwood=bundle([action(ovk, shop, pay, m), action(ovk_int, change_to, change, None)], fee)), uri, "MATCH", [])
    add("fake-change", "an attacker output sealed with the payer's internal OVK to look like change: the IVK shows it is not the payer's",
        tx(6, ironwood=bundle([action(ovk, shop, pay, m), action(ovk_int, attacker, change, None)], fee)), uri, "MISMATCH", ["EXTRA_OUTPUT"])
    add("note-mismatch", "the ciphertext shows the right payment but the note commitment on chain is for another note",
        tx(6, ironwood=bundle([action(ovk, shop, pay, m, fake_cmx=True), action(None, change_to, change, None)], fee)), uri,
        "MISMATCH", ["NOTE_MISMATCH", "RECIPIENT_MISSING", "UNREADABLE_OUTPUT"])
    prev = rb(32)
    t_uri = f"zcash:{t_addr}?amount=0.001"
    add("transparent-match", "a transparent payment from a transparent coin, change shielded; fee needs the input value",
        tx(6, tin=[(prev, 0, rb(107))], tout=[(pay, p2pkh(t_h160))], ironwood=bundle([action(None, change_to, 1_000_000 - pay - 15_000, None),
                                                                                       action(None, make_receiver(), 0, None)], -(1_000_000 - pay - 15_000))),
        t_uri, "MATCH", [], transparent_in_zat=1_000_000, spent_zat=0)
    add("transparent-fee-unknown", "same transaction without the transparent input value: the fee cannot be checked",
        tx(6, tin=[(prev, 0, rb(107))], tout=[(pay, p2pkh(t_h160))], ironwood=bundle([action(None, change_to, 1_000_000 - pay - 15_000, None),
                                                                                       action(None, make_receiver(), 0, None)], -(1_000_000 - pay - 15_000))),
        t_uri, "MISMATCH", ["FEE_UNKNOWN"], spent_zat=0)
    add("transparent-extra", "a shielded payment and a transparent output to an unknown address",
        tx(6, tout=[(40_000, p2pkh(rb(20)))], ironwood=bundle(good, fee + 40_000 + 5000)), uri, "MISMATCH", ["EXTRA_OUTPUT"])

    doc = {"comment": "Generated by tools/make_txcheck_vectors.py: synthetic, real wire format. Live testnet vectors are in 'live'.",
           "vectors": V}
    if OUT.exists():
        old = json.loads(OUT.read_text(encoding="utf-8"))
        doc["live"] = old.get("live", [])
    out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else OUT
    # LF on every system, so a rewrite on Windows leaves the tracked file byte for byte as it was
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(V)} vectors -> {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")


if __name__ == "__main__":
    main()
