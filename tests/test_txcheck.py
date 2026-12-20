"""zip321 txcheck: a built transaction against its payment request, before broadcast."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from zip321.mcp import TOOL, TX_TOOL, Server
from zip321.txcheck import (MATCH, MISMATCH, Q, _orchard_ovk, _prf_expand, aead_decrypt, aead_encrypt, check_transaction,
                            parse_tx, parse_ufvk, point_decode, point_encode, point_mul, zip317_fee)

ROOT = Path(__file__).resolve().parent.parent
DOC = json.loads((ROOT / "tests" / "data" / "txcheck-vectors.json").read_text(encoding="utf-8"))
VECTORS = DOC["vectors"]
LIVE = DOC.get("live", [])


def _cli(*args, stdin=None):
    return subprocess.run([sys.executable, "-m", "zip321", *args], capture_output=True, text=True, encoding="utf-8",
                          cwd=ROOT, input=stdin, timeout=120)


@pytest.mark.parametrize("v", VECTORS + LIVE, ids=[v["id"] for v in VECTORS + LIVE])
def test_vector(v):
    rep = check_transaction(v["tx"], v["uri"], v["ufvk"], **v.get("options", {}))
    assert rep.verdict == v["verdict"], rep.format()
    assert sorted(set(rep.codes)) == v["reasons"], rep.format()


def test_vectors_cover_each_attack():
    ids = {v["id"] for v in VECTORS}
    for must in ("match-ironwood", "wrong-address", "wrong-amount", "wrong-memo", "extra-output", "hidden-output",
                 "fee-too-high", "tampered-ciphertext", "wrong-network", "transparent-match"):
        assert must in ids
    assert sum(v["verdict"] == MATCH for v in VECTORS) >= 5 and sum(v["verdict"] == MISMATCH for v in VECTORS) >= 10


# ---------------------------------------------------------------- primitives

# zcash-test-vectors, orchard/key_components.py (first vector), as in the orchard crate's test_vectors/keys.rs
AK = bytes.fromhex("740bbe5d0580b2cad430180d02cc128b9a140d5e07c151721dc16d25d4e20f15")
NK = bytes.fromhex("9f2f826738945ad01f47f70db0c367c246c20c61ff5583948c39dea968fefd1b")
RIVK = bytes.fromhex("021ccf89604f5f7cc6e034b32d338908b819fbe325fee6458b56b4ca71a7e43d")
OVK = bytes.fromhex("bcc7065e59910b35993f59505be209b14bf02488750bbc8b1acdcf108c362004")


def test_orchard_ovk_matches_the_zcash_test_vector():
    assert _orchard_ovk(AK, NK, RIVK) == OVK


def test_internal_ovk_derivation_is_zip32():
    rivk_int = (int.from_bytes(_prf_expand(RIVK, b"\x83" + AK + NK), "little") % Q).to_bytes(32, "little")
    assert rivk_int != RIVK and _orchard_ovk(AK, NK, rivk_int) != OVK


def test_chacha20poly1305_rfc8439_vector():
    # RFC 8439 2.8.2 with an empty AAD is not given there; check round trip and tag rejection instead,
    # and the RFC 8439 2.4.2 keystream through the block function.
    key = bytes(range(32))
    sealed = aead_encrypt(key, b"Ladies and Gentlemen of the class of '99")
    assert aead_decrypt(key, sealed) == b"Ladies and Gentlemen of the class of '99"
    assert aead_decrypt(key, sealed[:-1] + bytes([sealed[-1] ^ 1])) is None
    from zip321.txcheck import _chacha20_xor

    k = bytes(range(32))
    nonce = bytes.fromhex("000000000000004a00000000")
    pt = (b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, "
          b"sunscreen would be it.")
    assert _chacha20_xor(k, 1, nonce, pt).hex().startswith("6e2e359a2568f98041ba0728dd0d6981e97e7aec1d4360c20a27afccfd9fae0b")


def test_poly1305_rfc8439_vector():
    from zip321.txcheck import _poly1305

    key = bytes.fromhex("85d6be7857556d337f4452fe42d506a80103808afb0db2fd4abff6af4149f51b")
    assert _poly1305(key, b"Cryptographic Forum Research Group").hex() == "a8061dc1305136c6c22b8baf0c0127a9"


def test_pallas_point_round_trip_and_scalar_mul():
    x = 1
    from zip321.txcheck import _sqrt

    while _sqrt(x ** 3 + 5) is None:
        x += 1
    g = point_decode(point_encode((x, _sqrt(x ** 3 + 5))))
    assert g is not None and point_decode(point_encode(g)) == g
    assert point_mul(Q, g) is None  # the group order
    assert point_mul(2, g) == point_mul(Q + 2, g)
    assert point_decode(b"\xff" * 32) is None and point_decode(b"\x00" * 31) is None


def test_ufvk_parse_and_errors():
    keys = parse_ufvk(VECTORS[0]["ufvk"])
    assert keys.network == "test" and keys.orchard_ovk and keys.orchard_ovk_internal
    for bad in ("", "uviewtest1qqqq", "utest1" + "q" * 60, VECTORS[0]["ufvk"][:-1] + "x"):
        with pytest.raises(ValueError):
            parse_ufvk(bad)
    rep = check_transaction(VECTORS[0]["tx"], VECTORS[0]["uri"], "not a key")
    assert rep.verdict == MISMATCH and rep.codes == ["INVALID_KEY"]


def test_parse_and_zip317():
    tx = parse_tx(bytes.fromhex(VECTORS[0]["tx"]))
    assert tx.version == 6 and len(tx.actions) == 2 and tx.value_balance == {"ironwood": 10_000}
    assert zip317_fee(tx, "test") == (2_000, 10_000)  # ZIP 2009 applies at this expiry height
    tx.expiry_height = 4_000_000
    assert zip317_fee(tx, "test") == (10_000, 10_000)


def test_unsupported_version_is_a_mismatch():
    v = VECTORS[0]
    rep = check_transaction("04000080" + v["tx"][8:], v["uri"], v["ufvk"])
    assert rep.verdict == MISMATCH and rep.codes == ["INVALID_TX"]


def test_report_lists_every_output_with_its_role():
    v = next(x for x in VECTORS if x["id"] == "match-ironwood")
    rep = check_transaction(v["tx"], v["uri"], v["ufvk"])
    roles = [o["role"] for o in rep.outputs]
    assert roles == ["payment 1", "change (this wallet's internal address)"]
    assert rep.outputs[0]["memo_text"] == "invoice 1042" and rep.fee_zat == 10_000 and rep.zip317_fee_zat == 2_000
    assert [w.code for w in rep.warnings] == ["FEE_ABOVE_CONVENTIONAL"]
    assert "payment 1" in rep.format() and rep.to_json()["verdict"] == MATCH


# ---------------------------------------------------------------- CLI and MCP


def test_cli_match_and_mismatch_exit_codes(tmp_path):
    good = next(x for x in VECTORS if x["id"] == "match-ironwood")
    bad = next(x for x in VECTORS if x["id"] == "wrong-address")
    key = tmp_path / "k.txt"
    key.write_text(good["ufvk"], encoding="utf-8")
    ok = _cli("txcheck", "--tx", good["tx"], "--uri", good["uri"], "--ufvk", f"@{key}")
    assert ok.returncode == 0 and ok.stdout.startswith("MATCH"), ok.stdout + ok.stderr
    no = _cli("txcheck", "--tx", "-", "--uri", bad["uri"], "--ufvk", f"@{key}", "--json", stdin=bad["tx"])
    assert no.returncode == 1 and json.loads(no.stdout)["verdict"] == MISMATCH
    missing = _cli("txcheck", "--tx", "@" + str(tmp_path / "nope.hex"), "--uri", bad["uri"], "--ufvk", good["ufvk"])
    assert missing.returncode == 2


def test_mcp_check_transaction_in_process():
    good = next(x for x in VECTORS if x["id"] == "match-ironwood")
    bad = next(x for x in VECTORS if x["id"] == "hidden-output")
    s = Server(None, good["ufvk"])
    assert s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"] == [TX_TOOL]
    call = lambda args: s.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",  # noqa: E731
                                  "params": {"name": "check_transaction", "arguments": args}})["result"]
    assert call({"tx_hex": good["tx"], "uri": good["uri"]})["structuredContent"]["verdict"] == MATCH
    r = call({"tx_hex": bad["tx"], "uri": bad["uri"]})["structuredContent"]
    assert r["verdict"] == MISMATCH and [x["code"] for x in r["reasons"]] == ["UNREADABLE_OUTPUT"]
    r = call({"tx_hex": bad["tx"], "uri": bad["uri"], "spent_zat": 1_000_000})["structuredContent"]
    assert [x["code"] for x in r["reasons"]] == ["HIDDEN_VALUE"]
    assert call({"tx_hex": good["tx"], "uri": good["uri"], "ufvk": "other"})["isError"]
    assert call({"tx_hex": good["tx"], "uri": good["uri"], "spent_zat": -1})["isError"]
    assert s.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                     "params": {"name": "check_payment_request", "arguments": {"uri": good["uri"]}}})["error"]["code"] == -32602


def test_mcp_tool_schema_has_no_key_field():
    assert "ufvk" not in TX_TOOL["inputSchema"]["properties"] and TX_TOOL["inputSchema"]["additionalProperties"] is False
    assert TOOL["name"] == "check_payment_request"


def test_mcp_both_tools_over_stdio(tmp_path):
    good = next(x for x in VECTORS if x["id"] == "match-ironwood")
    key = tmp_path / "k.txt"
    key.write_text(good["ufvk"], encoding="utf-8")
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "check_transaction", "arguments": {"tx_hex": good["tx"], "uri": good["uri"]}}}]
    body = "".join(json.dumps(m) + "\n" for m in msgs)
    proc = subprocess.run([sys.executable, "-m", "zip321", "mcp", "--policy", str(ROOT / "docs" / "guard" / "cafe-policy.json"),
                           "--ufvk", f"@{key}"], input=body.encode(), capture_output=True, cwd=ROOT, timeout=60)
    assert proc.returncode == 0, proc.stderr
    replies = [json.loads(line) for line in proc.stdout.decode().splitlines()]
    assert [t["name"] for t in replies[0]["result"]["tools"]] == ["check_payment_request", "check_transaction"]
    assert replies[1]["result"]["structuredContent"]["verdict"] == MATCH


def test_mcp_refuses_a_bad_key_and_no_tools():
    assert _cli("mcp", "--ufvk", "uviewtest1bad").returncode == 2
    assert _cli("mcp").returncode == 2


def test_vectors_are_reproducible(tmp_path):
    """The generator is deterministic: running it again gives the same synthetic vectors."""
    out = tmp_path / "txcheck-vectors.json"
    proc = subprocess.run([sys.executable, str(ROOT / "tools" / "make_txcheck_vectors.py"), str(out)],
                          capture_output=True, text=True, cwd=ROOT, timeout=300)
    assert proc.returncode == 0, proc.stderr
    assert out.read_bytes() == (ROOT / "tests" / "data" / "txcheck-vectors.json").read_bytes()
    again = json.loads(out.read_text(encoding="utf-8"))
    assert again["vectors"] == VECTORS and again.get("live", []) == LIVE
