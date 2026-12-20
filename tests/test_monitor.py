"""`python -m zip321 monitor`: protocol pieces, lag rules and the CLI, with fakes (no outside network)."""

import json
import socket
import struct
import threading

import pytest

from zip321 import cli, monitor
from zip321.monitor import (DATA, END_HEADERS, END_STREAM, GOAWAY, HEADERS, PING, SETTINGS, Endpoint, ProbeError,
                            assess, decode_lightd_info, frame, get_lightd_info, grpc_message, hpack_literal,
                            read_reply, request_bytes, run_once)


def _pb_varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def lightd_info(chain="main", height=3695707, estimated=3695708, vendor="ECC LightWalletD", version="v0.7.0"):
    def s(num, text):
        b = text.encode()
        return _pb_varint(num << 3 | 2) + _pb_varint(len(b)) + b

    def v(num, n):
        return _pb_varint(num << 3) + _pb_varint(n)

    return (s(1, version) + s(2, vendor) + v(3, 1) + s(4, chain) + v(5, 419200) + s(6, "c8e71055")
            + v(7, height) + s(8, "abc") + v(12, estimated) + s(99, "future field"))


def grpc_body(msg):
    return b"\x00" + struct.pack(">I", len(msg)) + msg


def server_frames(body, trailers=True):
    out = frame(SETTINGS, 0, 0, b"\x00\x03\x00\x00\x00\x64") + frame(PING, 0, 0, b"12345678")
    out += frame(HEADERS, END_HEADERS, 1, b"\x88") + frame(DATA, 0, 1, body)
    out += frame(HEADERS, END_HEADERS | END_STREAM, 1, b"\x00") if trailers else b""
    return out


class FakeSocket:
    def __init__(self, data, chunk=7):
        self.data, self.chunk, self.sent = data, chunk, []

    def recv(self, n):
        out, self.data = self.data[:self.chunk], self.data[self.chunk:]
        return out

    def send(self, b):
        self.sent.append(b)


# --- encoding ---

def test_frame_header_layout():
    f = frame(DATA, END_STREAM, 1, b"abc")
    assert f == b"\x00\x00\x03\x00\x01\x00\x00\x00\x01abc"


def test_hpack_literal_without_indexing_and_long_values():
    assert hpack_literal([("te", "trailers")]) == b"\x00\x02te\x08trailers"
    long = hpack_literal([("x", "a" * 200)])
    assert long[:3] == b"\x00\x01x" and long[3:5] == bytes([127, 200 - 127])


def test_request_is_preface_settings_headers_and_empty_grpc_message():
    req = request_bytes("zec.rocks")
    assert req.startswith(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n")
    assert monitor.SERVICE_PATH.encode() in req and b"application/grpc" in req and b"zec.rocks" in req
    assert req.endswith(frame(DATA, END_STREAM, 1, b"\x00\x00\x00\x00\x00"))
    assert b"https" in req and b"http" in request_bytes("h", tls=False)


def test_decode_lightd_info_reads_known_fields_and_skips_unknown():
    info = decode_lightd_info(lightd_info())
    assert info["chain_name"] == "main" and info["block_height"] == 3695707
    assert info["estimated_height"] == 3695708 and info["vendor"] == "ECC LightWalletD"
    assert info["taddr_support"] == 1 and info["sapling_activation_height"] == 419200


def test_truncated_protobuf_is_an_error():
    with pytest.raises(ProbeError):
        decode_lightd_info(lightd_info()[:-3])


def test_grpc_message_rejects_plain_text_replies():
    assert grpc_message(grpc_body(b"xyz")) == b"xyz"
    with pytest.raises(ProbeError, match="not a gRPC message: 'no available server'"):
        grpc_message(b"no available server\n")
    with pytest.raises(ProbeError, match="compressed"):
        grpc_message(b"\x01\x00\x00\x00\x00")
    with pytest.raises(ProbeError, match="truncated"):
        grpc_message(b"\x00\x00\x00\x00\x09abc")


# --- reading the reply ---

def test_read_reply_answers_settings_and_ping_and_returns_data():
    sock = FakeSocket(server_frames(grpc_body(lightd_info())))
    body = read_reply(sock.recv, sock.send)
    assert decode_lightd_info(grpc_message(body))["block_height"] == 3695707
    assert frame(SETTINGS, 1, 0) in sock.sent and frame(PING, 1, 0, b"12345678") in sock.sent


def test_read_reply_errors():
    with pytest.raises(ProbeError, match="closed"):
        sock = FakeSocket(server_frames(grpc_body(b"x"), trailers=False))
        read_reply(sock.recv, sock.send)
    with pytest.raises(ProbeError, match="GOAWAY"):
        sock = FakeSocket(frame(GOAWAY, 0, 0, b"\x00\x00\x00\x00\x00\x00\x00\x01"))
        read_reply(sock.recv, sock.send)
    with pytest.raises(ProbeError, match="reset"):
        sock = FakeSocket(frame(monitor.RST_STREAM, 0, 1, b"\x00\x00\x00\x08"))
        read_reply(sock.recv, sock.send)


def test_get_lightd_info_against_a_local_plaintext_server():
    """The whole call over a real socket, to a fake lightwalletd on 127.0.0.1 (h2c, no TLS)."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    got = {}

    def serve():
        conn, _ = srv.accept()
        with conn:
            data = b""
            want = len(request_bytes("127.0.0.1", tls=False))
            while len(data) < want:
                data += conn.recv(4096)
            got["request"] = data
            conn.sendall(server_frames(grpc_body(lightd_info(chain="test", height=4764890))))
            conn.recv(4096)

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    info = get_lightd_info("127.0.0.1", srv.getsockname()[1], timeout=5, tls=False)
    t.join(5)
    srv.close()
    assert info["chain_name"] == "test" and info["block_height"] == 4764890
    assert got["request"] == request_bytes("127.0.0.1", tls=False)


# --- endpoints and lag rules ---

def test_endpoint_parse():
    assert Endpoint.parse("zec.rocks") == Endpoint("zec.rocks", 443, "main", True)
    assert Endpoint.parse("testnet.zec.rocks:443") == Endpoint("testnet.zec.rocks", 443, "test", True)
    assert Endpoint.parse("plain://localhost:9067:regtest") == Endpoint("localhost", 9067, "regtest", False)
    with pytest.raises(ValueError):
        Endpoint.parse("host:443:mars")


def fake_call(table):
    def call(host, port, timeout, tls):
        v = table.get(host, OSError(f"unknown host {host}"))
        if isinstance(v, Exception):
            raise v
        return decode_lightd_info(v)
    return call


TABLE = {
    "a": lightd_info(height=1000),
    "b": lightd_info(height=998),
    "c": lightd_info(height=990),
    "d": OSError("connection refused"),
    "e": lightd_info(chain="test", height=1000),
    "t": lightd_info(chain="test", height=5000),
}


def eps(*names):
    return [Endpoint(n, 443, "test" if n == "t" else "main") for n in names]


def test_lag_is_measured_against_the_highest_on_the_same_network():
    rep = run_once(eps("a", "b", "c", "t"), max_lag=3, call=fake_call(TABLE))
    by = {r["endpoint"]: r for r in rep["endpoints"]}
    assert rep["best_height"] == {"main": 1000, "test": 5000}
    assert by["a:443"]["lag"] == 0 and by["b:443"]["lag"] == 2 and by["t:443"]["lag"] == 0
    assert by["c:443"]["lag"] == 10 and by["c:443"]["problems"] == ["10 blocks behind the highest main endpoint (limit 3)"]
    assert not rep["ok"]
    assert run_once(eps("a", "b", "t"), max_lag=3, call=fake_call(TABLE))["ok"]
    assert run_once(eps("a", "c"), max_lag=10, call=fake_call(TABLE))["ok"]


def test_down_and_wrong_chain_are_problems_and_do_not_set_the_best_height():
    rep = run_once(eps("a", "d", "e"), call=fake_call(TABLE))
    by = {r["endpoint"]: r for r in rep["endpoints"]}
    assert by["d:443"]["problems"] == ["down"] and "connection refused" in by["d:443"]["error"]
    assert by["e:443"]["problems"] == ["wrong chain: 'test', expected 'main'"]
    assert rep["best_height"] == {"main": 1000} and not rep["ok"]
    text = monitor.format_report(rep)
    assert "DOWN" in text and "PROBLEM" in text and "1/3 endpoints healthy" in text


def test_assess_without_any_healthy_endpoint():
    rs = [monitor.probe(e, 1, fake_call(TABLE)) for e in eps("d")]
    assert assess(rs, 3) == {} and rs[0].problems == ["down"]


# --- CLI ---

def test_cli_exit_codes_and_json(monkeypatch, capsys):
    real = monitor.run_once
    monkeypatch.setattr(monitor, "run_once", lambda e, t, m: real(e, t, m, call=fake_call(TABLE)))
    assert cli.main(["monitor", "--endpoint", "a", "--endpoint", "b", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and [e["block_height"] for e in out["endpoints"]] == [1000, 998]
    assert cli.main(["monitor", "--endpoint", "a", "--endpoint", "c"]) == 1
    assert "10 blocks behind" in capsys.readouterr().out
    assert cli.main(["monitor", "--endpoint", "a", "--endpoint", "c", "--max-lag", "20"]) == 0
    capsys.readouterr()
    assert cli.main(["monitor", "--endpoint", "x:1:mars"]) == 2


def test_cli_watch_repeats_and_prints_one_json_line_per_run(monkeypatch, capsys):
    calls = []
    table = dict(TABLE, **{h: lightd_info(chain="test", height=7) for h, _, n in monitor.DEFAULT_ENDPOINTS if n == "test"})

    def fake_run(endpoints, timeout, max_lag):
        calls.append([e.name for e in endpoints])
        return run_once(endpoints, timeout, max_lag, call=fake_call(table))

    monkeypatch.setattr(monitor, "run_once", fake_run)
    assert cli.main(["monitor", "--network", "test", "--watch", "0", "--count", "3", "--json"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3 and all(json.loads(x)["endpoints"] for x in lines)
    assert calls[0] == [f"{h}:{p}" for h, p, n in monitor.DEFAULT_ENDPOINTS if n == "test"]


def test_default_endpoints_cover_both_networks_and_are_documented():
    from pathlib import Path
    nets = {n for _, _, n in monitor.DEFAULT_ENDPOINTS}
    assert nets == {"main", "test"}
    doc = (Path(__file__).resolve().parents[1] / "docs" / "MONITOR.md").read_text(encoding="utf-8")
    for h, p, _ in monitor.DEFAULT_ENDPOINTS:
        assert f"{h}:{p}" in doc
