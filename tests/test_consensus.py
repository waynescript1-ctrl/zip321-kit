"""`monitor --consensus`: block hashes compared across servers and operators, with fakes (no outside network)."""

import json

import pytest

from zip321 import cli, monitor
from zip321.monitor import Endpoint, consensus_once, operator_of

A = bytes(range(32))
B = bytes(reversed(range(32)))


def block_id(height, h):
    return b"\x08" + monitor._pb_varint(height) + b"\x12\x20" + h


def compact_block(height, h, txids=()):
    out = b"\x10" + monitor._pb_varint(height) + b"\x1a\x20" + h
    for t in txids:
        vtx = b"\x12\x20" + t
        out += b"\x3a" + bytes([len(vtx)]) + vtx
    return out


def fake(chain):
    """chain: host -> (tip, {height: hash bytes}) ; a host missing from it is down."""
    def call(host, port, path, msg, timeout, tls):
        if host not in chain:
            raise OSError("connection refused")
        tip, blocks = chain[host]
        if path.endswith("GetLatestBlock"):
            return block_id(tip, blocks.get(tip, A))
        if path.endswith("GetBlock"):
            h = monitor.pb_fields(msg)[1][0]
            if h > tip:
                raise monitor.ProbeError("block not found")
            return compact_block(h, blocks.get(h, A))
        raise AssertionError(path)
    return call


EPS = [Endpoint("zec.rocks"), Endpoint("eu.zec.rocks"), Endpoint("us.zec.stardust.rest"),
       Endpoint("zcash.mysideoftheweb.com", 9067)]


def test_operator_of():
    assert operator_of("na.zec.rocks") == operator_of("zec.rocks") == "zec.rocks"
    assert operator_of("eu.zec.stardust.rest") == "stardust.rest"
    assert operator_of("lwd.example.co.uk") == "example.co.uk"


def test_all_agree():
    chain = {e.host: (1000, {}) for e in EPS}
    rep = consensus_once(EPS, call=fake(chain))
    n = rep["networks"]["main"]
    assert rep["ok"] and n["agree"] and n["height"] == 998 and n["operators"] == 3


def test_a_different_hash_is_a_fork():
    chain = {e.host: (1000, {}) for e in EPS}
    chain["zcash.mysideoftheweb.com"] = (1000, {998: B})
    rep = consensus_once(EPS, call=fake(chain))
    n = rep["networks"]["main"]
    assert not rep["ok"] and not n["agree"] and len(n["hashes"]) == 2
    bad = [e for e in n["endpoints"] if e["problems"]]
    assert [e["endpoint"] for e in bad] == ["zcash.mysideoftheweb.com:9067"]
    assert "fork or stale branch" in bad[0]["problems"][0]


def test_a_lagging_server_on_the_same_chain_and_on_another_branch():
    chain = {e.host: (1000, {}) for e in EPS}
    chain["zcash.mysideoftheweb.com"] = (900, {})
    rep = consensus_once(EPS, call=fake(chain))
    e = rep["networks"]["main"]["endpoints"][3]
    assert not rep["ok"] and "stalled" in e["problems"][0] and "same chain, only behind" in e["behind_check"]
    chain["zcash.mysideoftheweb.com"] = (900, {900: B})
    e = consensus_once(EPS, call=fake(chain))["networks"]["main"]["endpoints"][3]
    assert any("another branch" in p for p in e["problems"])


def test_one_operator_is_not_independent_and_an_explorer_counts():
    eps = [Endpoint("testnet.zec.rocks", 443, "test")]
    chain = {"testnet.zec.rocks": (500, {})}
    rep = consensus_once(eps, call=fake(chain))
    assert not rep["ok"] and "no independent confirmation" in rep["networks"]["test"]["problems"][0]
    rep = consensus_once(eps, call=fake(chain), explorers={"test": "https://x.example/block/{height}"},
                         fetch=lambda url, t: {"hash": A[::-1].hex()})
    assert rep["ok"] and rep["networks"]["test"]["operators"] == 2
    rep = consensus_once(eps, call=fake(chain), explorers={"test": "https://x.example/block/{height}"},
                         fetch=lambda url, t: {"hash": B[::-1].hex()})
    assert not rep["ok"] and len(rep["networks"]["test"]["hashes"]) == 2


def test_down_server():
    chain = {e.host: (1000, {}) for e in EPS[:3]}
    rep = consensus_once(EPS, call=fake(chain))
    assert not rep["ok"] and rep["networks"]["main"]["endpoints"][3]["problems"] == ["down"]


def test_format_and_cli(monkeypatch, capsys):
    chain = {e.host: (1000, {}) for e in EPS}
    text = monitor.format_consensus(consensus_once(EPS, call=fake(chain)))
    assert "AGREE" in text and "3 independent source(s), one hash" in text
    real = monitor.consensus_once
    monkeypatch.setattr(monitor, "consensus_once", lambda eps, *a, **k: real(eps, *a, call=fake(chain), **k))
    args = ["monitor", "--consensus", "--network", "main"]
    for e in EPS:
        args += ["--endpoint", f"{e.host}:{e.port}:main"]
    assert cli.main(args) == 0
    assert cli.main(args + ["--json"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out[out.index("{"):])["ok"] is True
    assert cli.main(args + ["--explorer", "main=https://no-placeholder"]) == 2


def test_block_and_transaction_decoding():
    t = bytes(range(32))
    blk = monitor.decode_compact_block(compact_block(7, A, [t]))
    assert blk["height"] == 7 and blk["hash"] == A[::-1].hex() and blk["txids"] == [t[::-1].hex()]
    assert monitor.tx_filter(t.hex()) == b"\x1a\x20" + t[::-1]
    with pytest.raises(ValueError):
        monitor.tx_filter("ab")
    assert monitor.decode_block_id(block_id(5, A)) == {"height": 5, "hash": A[::-1].hex()}


def test_window_update_is_sent_for_long_replies():
    from zip321.monitor import DATA, END_STREAM, frame, read_reply

    body = b"\x00" + (10).to_bytes(4, "big") + b"0123456789"
    data = frame(DATA, 0, 1, body[:8]) + frame(DATA, END_STREAM, 1, body[8:])
    sent = []
    buf = [data]

    def recv(n):
        out, buf[0] = buf[0][:n], buf[0][n:]
        return out

    assert read_reply(recv, sent.append) == body
    assert sent and sent[0][3] == monitor.WINDOW_UPDATE


# --- one transaction across servers (--consensus --txid) ---------------------------------------------

TXID = "ab" * 32


def fake_tx(answers):
    """answers: host -> (raw bytes, height) | None (not found) ; a host missing from it is down."""
    def call(host, port, path, msg, timeout, tls):
        assert path.endswith("GetTransaction") and msg == monitor.tx_filter(TXID)
        if host not in answers:
            raise OSError("connection refused")
        if answers[host] is None:
            raise monitor.ProbeError("reply is not a gRPC message")
        raw, h = answers[host]
        return b"\x0a" + monitor._pb_varint(len(raw)) + raw + b"\x10" + monitor._pb_varint(h)
    return call


def test_tx_all_agree():
    rep = monitor.tx_consensus(EPS, TXID, call=fake_tx({e.host: (b"tx", 900) for e in EPS}))
    assert rep["ok"] and rep["agree"] == 4 and rep["height"] == 900 and len(rep["operators"]) == 3
    assert "4 of 4 endpoints agree" in monitor.format_tx_consensus(rep)


def test_tx_hidden_other_bytes_other_height():
    ans = {"zec.rocks": (b"tx", 900), "eu.zec.rocks": (b"tx", 900), "us.zec.stardust.rest": (b"tx", 901),
           "zcash.mysideoftheweb.com": None}
    rep = monitor.tx_consensus(EPS, TXID, call=fake_tx(ans))
    assert not rep["ok"] and rep["agree"] == 2 and rep["operators"] == ["zec.rocks"]
    probs = {r["endpoint"]: r["problems"] for r in rep["endpoints"]}
    assert probs["us.zec.stardust.rest:443"] == ["other height (901 vs 900)"]
    assert probs["zcash.mysideoftheweb.com:9067"] == ["does not have the transaction the others have"]
    assert any("only 1 operator" in p for p in rep["problems"])
    ans["us.zec.stardust.rest"] = (b"forged", 900)
    rep = monitor.tx_consensus(EPS, TXID, call=fake_tx(ans))
    assert [r["problems"] for r in rep["endpoints"] if r["endpoint"].startswith("us.")] == [["other bytes"]]


def test_tx_nowhere_and_down():
    rep = monitor.tx_consensus(EPS[:2], TXID, call=fake_tx({"zec.rocks": None}))
    assert not rep["ok"] and rep["problems"] == ["no endpoint has the transaction"]
    assert [r["problems"] for r in rep["endpoints"]] == [["not found"], ["down"]]
    with pytest.raises(ValueError):
        monitor.tx_consensus(EPS, "zz", call=fake_tx({}))


def test_cli_txid_bad(capsys):
    assert cli.main(["monitor", "--consensus", "--txid", "12", "--endpoint", "zec.rocks"]) == 2
