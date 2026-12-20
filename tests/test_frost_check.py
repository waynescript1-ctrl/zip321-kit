"""frost-check: FROST (RedPallas) authorizations against ZIP 321 requests and payment rows.

Fixtures, all public:
* tests/data/frost/group.json, auth-12.json, auth-23.json, auth-lone1.json: a fresh 2-of-3 DKG made with
  ashyq-qor's signer (Zcash Foundation crates reddsa 0.5.1 + frost-core 0.6.0) for these tests; the treasurers
  signed request.txt, a ZIP 321 URI; auth-lone1 is what one share can sign alone. The secret shares were deleted.
* docs/runs/frost-ashyq-run6.json: the group, the authorization and the payout row of ashyq-qor's live run 6
  on testnet (tx 1aca7bf3…7518, block 4764092), copied unchanged.
* tests/data/frost/run6.public-key-package*.json: the same run 6 group written as a frost-core PublicKeyPackage
  (serde JSON, 1.x/2.x and 0.6 field names) by hand from the struct definitions; not produced by frost-client.
"""

import copy
import json
from pathlib import Path

import pytest

from zip321 import cli, frost
from zip321.uri import build, Payment, parse

ROOT = Path(__file__).resolve().parents[1]
FX = ROOT / "tests" / "data" / "frost"
RUN6 = ROOT / "docs" / "runs" / "frost-ashyq-run6.json"
REQUEST = (FX / "request.txt").read_text(encoding="utf-8")
TXID6 = "1aca7bf3ca5cd67c44e5b1812caa5db7128714680b03b08b6c0f162da0267518"


def _load(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


def _statuses(rep):
    return {x.what: x.status for x in rep.lines}


GROUP = frost.load_group(_load("group.json"))
AUTH12 = frost.load_authorizations(_load("auth-12.json"))[0]
AUTH23 = frost.load_authorizations(_load("auth-23.json"))[0]
LONE = frost.load_authorizations(_load("auth-lone1.json"))[0]
RUN6_DOC = json.loads(RUN6.read_text(encoding="utf-8"))
G6 = frost.load_group(RUN6_DOC)
A6 = frost.load_authorizations(RUN6_DOC)[0]
ROW6 = RUN6_DOC["rows"][0]


def test_pallas_basepoint_round_trip():
    assert frost.encode_point(frost.BASE) == frost.SPENDAUTH_BASEPOINT
    assert frost.encode_point(frost.decode_point(GROUP.vk)) == GROUP.vk


def test_two_of_three_signatures_verify_and_one_share_does_not():
    for a in (AUTH12, AUTH23):
        rk = frost.randomize_key(GROUP.vk, a.randomizer)
        assert frost.verify_redpallas(rk, a.message, a.signature)
    rk = frost.randomize_key(GROUP.vk, LONE.randomizer)
    assert not frost.verify_redpallas(rk, LONE.message, LONE.signature)
    assert AUTH12.message == AUTH23.message == REQUEST.encode()
    assert AUTH12.signature != AUTH23.signature


def test_signed_request_passes_end_to_end():
    rep = frost.run(REQUEST, GROUP, AUTH12)
    assert rep.ok and _statuses(rep)["signed request"] == "PASS" and _statuses(rep)["signature"] == "PASS"
    rep = frost.run(None, GROUP, AUTH23)  # no request: the signed URI is the request
    assert rep.ok


def test_one_share_is_refused():
    rep = frost.run(REQUEST, GROUP, LONE)
    assert not rep.ok and _statuses(rep)["signature"] == "FAIL"


@pytest.mark.parametrize("change", ["amount", "address", "memo"])
def test_another_request_is_refused(change):
    p = parse(REQUEST).payments[0]
    kw = {"address": p.address, "amount_zat": p.amount_zat, "memo": p.memo}
    if change == "amount":
        kw["amount_zat"] = 1_500_000  # a misplaced decimal point
    elif change == "memo":
        kw["memo"] = b"invoice 62: robot kit"
    else:
        kw["address"] = "utest1y28lfjqqce8f6uurmlheazhftwkplamz2vdmvt2evkpdymd5lzh4eaawn5zqv9l0d99smzgx4fm4nd07d73k5vkdvqmdjq9d6ycnl8jg"
    other = build(Payment(**kw), network="test")
    rep = frost.run(other, GROUP, AUTH12)
    assert not rep.ok
    line = [x for x in rep.lines if x.what == "signed request"][0]
    assert line.status == "FAIL" and change in line.detail


def test_same_request_written_differently_passes():
    other = REQUEST.replace("amount=0.0015", "amount=0.00150000")
    rep = frost.run(other, GROUP, AUTH12)
    assert rep.ok and "written differently" in [x for x in rep.lines if x.what == "signed request"][0].detail


def test_tampered_message_signature_or_randomizer_fail():
    for field_name in ("message", "signature", "randomizer"):
        a = copy.copy(AUTH12)
        v = bytearray(getattr(a, field_name))
        v[0] ^= 1
        setattr(a, field_name, bytes(v))
        assert _statuses(frost.run(REQUEST, GROUP, a))["signature"] == "FAIL", field_name


def test_another_group_is_refused():
    rep = frost.run(REQUEST, G6, AUTH12)
    assert _statuses(rep)["group key"] == "FAIL"


def test_live_run_6_authorization_and_row():
    assert A6.auth_id == "b46da344a32cfc7e"
    rep = frost.run(None, G6, A6, ROW6)
    s = _statuses(rep)
    assert rep.ok, rep.format()
    assert s["signature"] == "PASS" and s["amount"] == "PASS" and s["memo names the authorization"] == "PASS"
    assert s["address"] == "WARN"  # the payout text names the recipient by label: said, not hidden
    assert "fee 10000" in [x for x in rep.lines if x.what == "amount"][0].detail


def test_live_run_6_wrong_row_amount_or_other_authorization_fail():
    row = dict(ROW6, amount_zat=260_000)  # more than amount + fee headroom
    assert _statuses(frost.run(None, G6, A6, row))["amount"] == "FAIL"
    row = dict(ROW6, memo_raw=ROW6["memo_raw"].replace("b46da344a32cfc7e", "0123456789abcdef"))
    assert _statuses(frost.run(None, G6, A6, row))["memo names the authorization"] == "FAIL"


def test_ashyq_payout_text_against_a_request():
    addr = parse(REQUEST).payments[0].address
    ok = build(Payment(address=addr, amount_zat=150_000), network="test")
    rep = frost.run(ok, G6, A6)
    s = _statuses(rep)
    assert s["signed amount"] == "PASS" and s["signed network"] == "PASS" and s["signed recipient"] == "WARN"
    bad = build(Payment(address=addr, amount_zat=140_000), network="test")
    assert _statuses(frost.run(bad, G6, A6))["signed amount"] == "FAIL"


@pytest.mark.parametrize("name", ["run6.public-key-package.json", "run6.public-key-package-0.6.json"])
def test_frost_core_public_key_package_reads_as_the_same_group(name):
    g = frost.load_group(_load(name))
    assert g.vk == G6.vk and g.shares == G6.shares
    assert frost.run(None, g, A6, ROW6).ok


def test_unknown_ciphersuite_or_version_is_refused():
    doc = _load("run6.public-key-package.json")
    doc["header"]["ciphersuite"] = "FROST-ED25519-SHA512-v1"
    with pytest.raises(frost.FormatError):
        frost.load_group(doc)
    doc = _load("run6.public-key-package.json")
    doc["header"]["version"] = 1
    with pytest.raises(frost.FormatError):
        frost.load_group(doc)
    with pytest.raises(frost.FormatError):
        frost.load_group({"something": 1})


def test_raw_authorization_from_hex():
    a = frost.raw_authorization(AUTH12.message, AUTH12.signature.hex(), AUTH12.randomizer.hex())
    assert frost.run(REQUEST, GROUP, a).ok
    with pytest.raises(frost.FormatError):
        frost.raw_authorization(b"x", "00" * 63, None)


def test_message_that_names_nothing_fails():
    a = copy.copy(AUTH12)
    a.message = b"pay bob"
    assert _statuses(frost.run(REQUEST, GROUP, a))["signed message"] == "FAIL"


def test_chain_check_with_fakes():
    from zip321 import monitor

    def call(host, port, path, msg, timeout, tls):
        if path.endswith("GetTransaction"):
            assert msg == monitor.tx_filter(TXID6)
            return b"\x0a\x03abc\x10" + monitor._pb_varint(4764092)
        if path.endswith("GetBlock"):
            vtx = b"\x12\x20" + bytes.fromhex(TXID6)[::-1]
            return b"\x10" + monitor._pb_varint(4764092) + b"\x1a\x20" + bytes(32) + b"\x3a" + bytes([len(vtx)]) + vtx
        raise AssertionError(path)

    rep = frost.Report()
    frost.check_chain(rep, ROW6, monitor.Endpoint("lwd.example", 443, "test"), "https://x.example/tx/{txid}",
                      call=call, fetch=lambda url, t: {"blockHash": "00" * 32, "blockHeight": "4764092",
                                                       "valueBalanceZat": "10000"}, fee=10_000)
    s = _statuses(rep)
    assert s == {"on chain": "PASS", "second source": "PASS", "fee on chain": "PASS"}, rep.format()
    rep = frost.Report()
    frost.check_chain(rep, dict(ROW6, block_height=4764093), monitor.Endpoint("lwd.example", 443, "test"), call=call)
    assert _statuses(rep)["on chain"] == "FAIL"


def test_cli(capsys):
    assert cli.main(["frost-check", "--group", str(FX / "group.json"), "--auth", str(FX / "auth-12.json")]) == 0
    assert cli.main(["frost-check", "--group", str(FX / "group.json"), "--auth", str(FX / "auth-lone1.json")]) == 1
    assert cli.main(["frost-check", "--group", str(RUN6), "--auth", str(RUN6), "--export", str(RUN6)]) == 0
    out = capsys.readouterr().out
    assert "FROST:b46da344a32cfc7e" in out
    assert cli.main(["frost-check", "--group", str(FX / "group.json"), "--message-file", str(FX / "request.txt"),
                     "--signature", AUTH12.signature.hex(), "--randomizer", AUTH12.randomizer.hex(), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert cli.main(["frost-check", "--group", str(FX / "group.json")]) == 2
    assert cli.main(["frost-check", "--group", str(FX / "group.json"), "--auth", str(FX / "auth-12.json"), "--live"]) == 2


def test_fixtures_hold_no_secret_share():
    for p in list(FX.glob("*")) + [RUN6]:
        text = p.read_text(encoding="utf-8")
        assert "signing_share" not in text and "secret_share" not in text
