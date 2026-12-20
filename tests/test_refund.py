"""zip321 refund-check on the three real testnet refunds of docs/runs/refund-check-2026-12-20.txt (replayed offline)."""

import json
from pathlib import Path

import pytest

from zip321.cli import main
from zip321.mcp import Server
from zip321.monitor import ProbeError
from zip321.refund import NOT_FOUND, PENDING, REFUNDED, SHORT, WRONG_ADDRESS, RefundInputError, check_refund, fetch
from zip321.uri import Payment, build

ROOT = Path(__file__).resolve().parents[1]
REC = json.loads((ROOT / "docs" / "live" / "refund-live.json").read_text(encoding="utf-8"))
R = {r["case"]: r for r in REC["refunds"]}
CUSTOMER = (ROOT / "docs" / "live" / "refund-customer.ufvk.txt").read_text().strip()
PROVIDER = (ROOT / "docs" / "live" / "refund-provider.ufvk.txt").read_text().strip()
TO = R["full"]["paid_to"]
STRANGER = R["wrong"]["paid_to"]


def run(case, uri=None, conf=3, provider=False, **kw):
    r = R[case]
    return check_refund(uri or r["uri"], CUSTOMER, tx_hex=r["tx"], txid=r["txid"], confirmations=conf,
                        provider_ufvk=PROVIDER if provider else None, **kw)


def test_the_record_is_the_live_run():
    log = (ROOT / "docs" / "runs" / "refund-check-2026-12-20.txt").read_text(encoding="utf-8")
    assert [R[c]["verdict"] for c in ("full", "short", "wrong")] == [REFUNDED, SHORT, NOT_FOUND]
    assert R["wrong"]["verdict_with_provider_key"] == WRONG_ADDRESS and R["full"]["at_once"] == PENDING
    for r in REC["refunds"]:
        assert len(r["txid"]) == 64 and r["txid"] in log and r["height"] > 4765000
    assert "REFUND CHECK: PENDING (once confirmed: REFUNDED)" in log


def test_full_refund():
    rep = run("full")
    assert rep.verdict == REFUNDED and rep.exit_code == 0
    assert rep.received_zat == rep.to_requested_address_zat == 30000 and rep.difference_zat is None
    assert not [c for c, _ in rep.warnings if c.startswith("MEMO")]
    assert rep.ask_provider == []


def test_unconfirmed_is_pending_with_the_expected_verdict():
    rep = run("full", conf=0)
    assert rep.verdict == PENDING and rep.expected == REFUNDED and rep.exit_code == 3
    assert f"height {rep.expiry_height}" in rep.next_step
    assert run("full", conf=2).verdict == PENDING
    assert run("full", conf=1, min_confirmations=1).verdict == REFUNDED


def test_expired_unmined_is_not_found():
    rep = check_refund(R["full"]["uri"], CUSTOMER, tx_hex=R["full"]["tx"], height=0, tip=R["full"]["height"] + 500)
    assert rep.verdict == NOT_FOUND and "expired" in rep.reason


def test_short_refund_names_the_missing_amount():
    rep = run("short")
    assert rep.verdict == SHORT and rep.difference_zat == -5000
    assert "0.00005 ZEC" in rep.format() and any(TO in q for q in rep.ask_provider)


def test_wrong_address_needs_the_providers_key():
    alone = run("wrong")
    assert alone.verdict == NOT_FOUND and "nothing this viewing key can read" in alone.reason
    assert any("outgoing viewing key" in q for q in alone.ask_provider)
    rep = run("wrong", provider=True)
    assert rep.verdict == WRONG_ADDRESS and STRANGER in rep.reason
    roles = sorted(o["role"] for o in rep.outputs)
    assert roles == ["paid to someone else", "provider's change"]


def test_overpaid_is_refunded_with_a_warning():
    uri = build(Payment(address=TO, amount_zat=20000, memo=b"refund R-1 zip321-kit 2026-12-20"), network="test")
    rep = run("full", uri=uri)
    assert rep.verdict == REFUNDED and rep.difference_zat == 10000
    assert ("OVERPAID", "0.0001 ZEC more than requested") in rep.warnings and rep.ask_provider


def test_memo_of_another_order_is_flagged():
    rep = run("full", uri=R["short"]["uri"])  # R-2's request, R-1's refund: amount right, memo not
    assert rep.verdict == REFUNDED and [c for c, _ in rep.warnings if c == "MEMO_MISMATCH"]
    assert any("memo does not match" in q for q in rep.ask_provider)


def test_not_on_chain():
    rep = check_refund(R["full"]["uri"], CUSTOMER, tx_hex=None, txid="ab" * 32)
    assert rep.verdict == NOT_FOUND and not rep.found and "ab" * 32 in rep.ask_provider[0]


@pytest.mark.parametrize("bad", ["network", "two-payments", "not-my-address", "bad-key", "bad-tx"])
def test_bad_input_gives_no_verdict(bad):
    uri, key, tx = R["full"]["uri"], CUSTOMER, R["full"]["tx"]
    if bad == "network":
        uri = "zcash:u1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqcetkxf?amount=0.0003"
    elif bad == "two-payments":
        uri = f"zcash:?address={TO}&amount=0.0003&address.1={TO}&amount.1=0.0001"
    elif bad == "not-my-address":
        uri = build(Payment(address=STRANGER, amount_zat=30000), network="test")
    elif bad == "bad-key":
        key = "uviewtest1qqqq"
    else:
        tx = tx[:-10]
    with pytest.raises(RefundInputError):
        check_refund(uri, key, tx_hex=tx, confirmations=3)


def test_cli_offline_and_json(capsys, tmp_path):
    hexf = tmp_path / "tx.hex"
    hexf.write_text(R["short"]["tx"])
    argv = ["refund-check", "--request", R["short"]["uri"], "--tx", f"@{hexf}", "--confirmations", "5",
            "--ufvk", str("@" + str(ROOT / "docs" / "live" / "refund-customer.ufvk.txt"))]
    assert main(argv) == 1
    assert "REFUND CHECK: SHORT" in capsys.readouterr().out
    assert main(argv + ["--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["schema"] == "zip321-kit/refund-check/v1" and doc["verdict"] == SHORT
    assert doc["requested_zat"] == 30000 and doc["received_zat"] == 25000 and doc["support"]["ask_provider"]
    assert main(argv[:-2] + ["--ufvk", "uviewtest1nope"]) == 2
    assert main(["refund-check", "--request", R["short"]["uri"], "--ufvk", CUSTOMER]) == 2  # no txid, no tx
    assert main(["refund-check", "--request", R["short"]["uri"], "--ufvk", CUSTOMER, "--txid", "xyz"]) == 2


def _fake_call(tx_hex, height, tip):
    from zip321.monitor import RPC, _pb_varint

    def call(host, port, path, message, timeout, tls):
        if path == RPC + "GetLatestBlock":
            return b"\x08" + _pb_varint(tip)
        if tx_hex is None:
            raise ProbeError("reply is not a gRPC message")
        data = bytes.fromhex(tx_hex)
        return b"\x0a" + _pb_varint(len(data)) + data + b"\x10" + _pb_varint(height)
    return call


def test_fetch_reads_lightwalletd_replies():
    r = R["full"]
    assert fetch(r["txid"], call=_fake_call(r["tx"], r["height"], r["height"] + 4)) == (r["tx"], r["height"], r["height"] + 4)
    assert fetch(r["txid"], call=_fake_call(r["tx"], 2 ** 64 - 1, 10))[1] == 0  # mempool sent as -1
    assert fetch(r["txid"], call=_fake_call(None, 0, 10)) == (None, None, 10)


def _mcp(server, name, args):
    return server.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": name, "arguments": args}})


def test_mcp_check_refund():
    r = R["short"]
    s = Server(None, refund_ufvk=CUSTOMER, fetch=lambda txid, host, port, tls: (r["tx"], r["height"], r["height"] + 9))
    tools = s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
    assert [t["name"] for t in tools] == ["check_refund"]
    out = _mcp(s, "check_refund", {"uri": r["uri"], "txid": r["txid"]})["result"]
    assert not out["isError"] and out["structuredContent"]["verdict"] == SHORT
    assert out["structuredContent"]["confirmations"] == 10 and "lightwalletd testnet.zec.rocks" in out["structuredContent"]["source"]
    off = _mcp(s, "check_refund", {"uri": R["full"]["uri"], "tx_hex": R["full"]["tx"], "confirmations": 0})["result"]
    assert off["structuredContent"]["verdict"] == PENDING and off["structuredContent"]["expected"] == REFUNDED
    for bad in ({"uri": r["uri"]}, {"uri": r["uri"], "txid": "zz"}, {"uri": r["uri"], "txid": r["txid"], "key": "x"},
                {"uri": r["uri"], "tx_hex": r["tx"], "confirmations": True}):
        assert _mcp(s, "check_refund", bad)["result"]["isError"]
    assert Server(None).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"] == []
