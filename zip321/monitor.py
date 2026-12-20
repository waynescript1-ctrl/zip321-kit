"""Read-only health check of public Zcash light-client servers (lightwalletd / Zaino gRPC).

Each endpoint is asked ``cash.z.wallet.sdk.rpc.CompactTxStreamer/GetLightdInfo`` (an empty request,
no keys, nothing written). The reply gives the chain name, the server's block height, the
backing node's estimated height and the server version. Endpoints are then compared per network:
an endpoint is a problem if it does not answer, answers for the wrong chain, or is more than
``max_lag`` blocks behind the highest height seen on its network.

No third-party packages: the call is a single gRPC unary request over a minimal HTTP/2 client
written on the standard library (TLS with ALPN ``h2``, one stream, an HPACK literal request header
block; response headers are not decoded, only DATA frames are read).
"""

from __future__ import annotations

import json
import socket
import ssl
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

SERVICE_PATH = "/cash.z.wallet.sdk.rpc.CompactTxStreamer/GetLightdInfo"

# Public servers that answered on 2026-12-20 (zec.rocks is the default of zcash-devtool; its
# regional mirrors are the ones wallets list). mainnet.lightwalletd.com, lwd1/lwd2.zcash-infra.com
# and lightwalletd(.testnet).electriccoin.co no longer resolve in DNS; testnet.lightwalletd.com:9067
# timed out; zaino.unsafe.zec.rocks answers HTTP/2 but with 'no available server', not gRPC.
# Any of them can be checked with --endpoint.
DEFAULT_ENDPOINTS: tuple[tuple[str, int, str], ...] = (
    ("zec.rocks", 443, "main"),
    ("na.zec.rocks", 443, "main"),
    ("eu.zec.rocks", 443, "main"),
    ("ap.zec.rocks", 443, "main"),
    ("sa.zec.rocks", 443, "main"),
    ("zcash.mysideoftheweb.com", 9067, "main"),
    ("testnet.zec.rocks", 443, "test"),
)

PREFACE = b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"
DATA, HEADERS, RST_STREAM, SETTINGS, PING, GOAWAY = 0x0, 0x1, 0x3, 0x4, 0x6, 0x7
END_STREAM, ACK, END_HEADERS = 0x1, 0x1, 0x4


class ProbeError(Exception):
    pass


# --- protocol pieces (pure functions, tested without a network) ---------------------------------

def frame(ftype: int, flags: int, stream: int, payload: bytes = b"") -> bytes:
    return struct.pack(">I", len(payload))[1:] + bytes([ftype, flags]) + struct.pack(">I", stream & 0x7FFFFFFF) + payload


def _hpack_int(value: int, prefix_bits: int = 7) -> bytes:
    limit = (1 << prefix_bits) - 1
    if value < limit:
        return bytes([value])
    out, value = bytearray([limit]), value - limit
    while value >= 128:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def hpack_literal(headers: list[tuple[str, str]]) -> bytes:
    """Header block of 'literal without indexing, new name' entries, no Huffman (RFC 7541 6.2.2)."""
    out = bytearray()
    for name, value in headers:
        n, v = name.encode("ascii"), value.encode("ascii")
        out += b"\x00" + _hpack_int(len(n)) + n + _hpack_int(len(v)) + v
    return bytes(out)


def request_bytes(host: str, tls: bool = True) -> bytes:
    """Everything the client sends: preface, SETTINGS, HEADERS and one DATA frame (empty message)."""
    block = hpack_literal([
        (":method", "POST"), (":scheme", "https" if tls else "http"), (":path", SERVICE_PATH),
        (":authority", host), ("content-type", "application/grpc"), ("te", "trailers"),
        ("user-agent", "zip321-kit-monitor"),
    ])
    return (PREFACE + frame(SETTINGS, 0, 0) + frame(HEADERS, END_HEADERS, 1, block)
            + frame(DATA, END_STREAM, 1, b"\x00\x00\x00\x00\x00"))


def _varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = result = 0
    while True:
        if i >= len(buf):
            raise ProbeError("truncated protobuf varint")
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, i
        shift += 7


LIGHTD_FIELDS = {1: "version", 2: "vendor", 3: "taddr_support", 4: "chain_name", 5: "sapling_activation_height",
                 6: "consensus_branch_id", 7: "block_height", 8: "git_commit", 9: "branch", 10: "build_date",
                 12: "estimated_height", 13: "zcashd_build", 14: "zcashd_subversion"}


def decode_lightd_info(msg: bytes) -> dict:
    """Decode a LightdInfo protobuf (service.proto); unknown fields are skipped."""
    out, i = {}, 0
    while i < len(msg):
        key, i = _varint(msg, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            val, i = _varint(msg, i)
        elif wire == 2:
            ln, i = _varint(msg, i)
            if i + ln > len(msg):
                raise ProbeError("truncated protobuf field")
            val, i = msg[i:i + ln], i + ln
        elif wire == 1:
            val, i = msg[i:i + 8], i + 8
        elif wire == 5:
            val, i = msg[i:i + 4], i + 4
        else:
            raise ProbeError(f"unsupported protobuf wire type {wire}")
        name = LIGHTD_FIELDS.get(num)
        if name:
            out[name] = val.decode("utf-8", "replace") if isinstance(val, bytes) else val
    return out


def grpc_message(body: bytes) -> bytes:
    if len(body) < 5 or body[0] not in (0, 1):
        text = body[:80].decode("utf-8", "replace").strip()
        raise ProbeError("reply is not a gRPC message" + (f": {text!r}" if text else ""))
    if body[0] == 1:
        raise ProbeError("compressed gRPC reply not supported")
    (ln,) = struct.unpack(">I", body[1:5])
    if len(body) < 5 + ln:
        raise ProbeError("truncated gRPC message")
    return body[5:5 + ln]


def read_reply(recv, send) -> bytes:
    """Read frames until stream 1 ends; answer SETTINGS and PING; return the DATA bytes of stream 1."""
    buf, body = b"", b""

    def take(n: int) -> bytes:
        nonlocal buf
        while len(buf) < n:
            chunk = recv(65536)
            if not chunk:
                raise ProbeError("connection closed before the reply ended")
            buf += chunk
        out, buf = buf[:n], buf[n:]
        return out

    while True:
        head = take(9)
        ln = int.from_bytes(head[:3], "big")
        ftype, flags = head[3], head[4]
        stream = int.from_bytes(head[5:9], "big") & 0x7FFFFFFF
        payload = take(ln)
        if ftype == SETTINGS and not flags & ACK:
            send(frame(SETTINGS, ACK, 0))
        elif ftype == PING and not flags & ACK:
            send(frame(PING, ACK, 0, payload))
        elif ftype == GOAWAY:
            code = int.from_bytes(payload[4:8], "big") if len(payload) >= 8 else -1
            raise ProbeError(f"server sent GOAWAY (error code {code})")
        elif ftype == RST_STREAM and stream == 1:
            raise ProbeError(f"server reset the stream (error code {int.from_bytes(payload[:4], 'big')})")
        elif stream == 1 and ftype == DATA:
            body += payload
            if flags & END_STREAM:
                return body
        elif stream == 1 and ftype == HEADERS and flags & END_STREAM:
            return body


def get_lightd_info(host: str, port: int, timeout: float = 10.0, tls: bool = True) -> dict:
    """One GetLightdInfo call. Raises ProbeError or OSError."""
    raw = socket.create_connection((host, port), timeout=timeout)
    try:
        if tls:
            ctx = ssl.create_default_context()
            ctx.set_alpn_protocols(["h2"])
            sock = ctx.wrap_socket(raw, server_hostname=host)
            if sock.selected_alpn_protocol() != "h2":
                raise ProbeError("server did not agree to HTTP/2 (ALPN h2)")
        else:
            sock = raw
        sock.settimeout(timeout)
        sock.sendall(request_bytes(host, tls))
        body = read_reply(sock.recv, sock.sendall)
        return decode_lightd_info(grpc_message(body))
    finally:
        raw.close()


# --- monitoring ----------------------------------------------------------------------------------

@dataclass
class Endpoint:
    host: str
    port: int = 443
    network: str = "main"
    tls: bool = True

    @property
    def name(self) -> str:
        return f"{self.host}:{self.port}"

    @classmethod
    def parse(cls, spec: str) -> "Endpoint":
        """``host[:port[:network]]``; a ``plain://`` prefix turns TLS off."""
        tls = not spec.startswith("plain://")
        spec = spec.removeprefix("plain://").removeprefix("https://")
        parts = spec.split(":")
        host = parts[0]
        port = int(parts[1]) if len(parts) > 1 and parts[1] else 443
        network = parts[2] if len(parts) > 2 else ("test" if "test" in host else "main")
        if not host or network not in ("main", "test", "regtest"):
            raise ValueError(f"bad endpoint {spec!r}: host[:port[:main|test|regtest]]")
        return cls(host, port, network, tls)


@dataclass
class Result:
    endpoint: str
    network: str
    ok: bool
    latency_ms: float | None = None
    chain_name: str | None = None
    block_height: int | None = None
    estimated_height: int | None = None
    vendor: str | None = None
    version: str | None = None
    error: str | None = None
    lag: int | None = None
    problems: list[str] = field(default_factory=list)


def probe(ep: Endpoint, timeout: float, call=get_lightd_info, clock=time.perf_counter) -> Result:
    start = clock()
    try:
        info = call(ep.host, ep.port, timeout, ep.tls)
    except (OSError, ProbeError, ValueError) as exc:
        msg = str(exc) or type(exc).__name__
        return Result(ep.name, ep.network, False, round((clock() - start) * 1000, 1), error=f"{type(exc).__name__}: {msg}")
    return Result(ep.name, ep.network, True, round((clock() - start) * 1000, 1), info.get("chain_name"),
                  info.get("block_height"), info.get("estimated_height"), info.get("vendor"), info.get("version"))


def assess(results: list[Result], max_lag: int) -> dict:
    """Fill in lag and problems; return the per-network best heights."""
    best: dict[str, int] = {}
    for r in results:
        if r.ok and r.chain_name == r.network and r.block_height is not None:
            best[r.network] = max(best.get(r.network, 0), r.block_height)
    for r in results:
        if not r.ok:
            r.problems.append("down")
            continue
        if r.chain_name != r.network:
            r.problems.append(f"wrong chain: {r.chain_name!r}, expected {r.network!r}")
            continue
        if r.block_height is None:
            r.problems.append("no block height in the reply")
            continue
        r.lag = best[r.network] - r.block_height
        if r.lag > max_lag:
            r.problems.append(f"{r.lag} blocks behind the highest {r.network} endpoint (limit {max_lag})")
    return best


def run_once(endpoints: list[Endpoint], timeout: float = 10.0, max_lag: int = 3, call=get_lightd_info) -> dict:
    with ThreadPoolExecutor(max_workers=max(1, len(endpoints))) as pool:
        results = list(pool.map(lambda ep: probe(ep, timeout, call), endpoints))
    best = assess(results, max_lag)
    return {
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "max_lag": max_lag,
        "best_height": best,
        "ok": not any(r.problems for r in results),
        "endpoints": [asdict(r) for r in results],
    }


def _problem_text(r: dict, max_lag: int, lang: str) -> str | None:
    """The human-readable problem of a healthy-answering endpoint, in ``lang`` (JSON keeps the English one)."""
    from .clitext import t

    if r["chain_name"] != r["network"]:
        return t("monitor", "wrong_chain", lang, chain=r["chain_name"], net=r["network"])
    if r["block_height"] is None:
        return t("monitor", "no_height", lang)
    if r["lag"] is not None and r["lag"] > max_lag:
        return t("monitor", "lag", lang, lag=r["lag"], net=r["network"], max_lag=max_lag)
    return None


def format_report(report: dict, lang: str = "en") -> str:
    from .clitext import t

    def m(key, **kw):
        return t("monitor", key, lang, **kw)

    statuses = {k: m(f"status_{k}") for k in ("ok", "down", "problem")}
    sw = max(8, *(len(s) + 1 for s in statuses.values()))
    lines = [m("title", time=report["checked_at"], max_lag=report["max_lag"])]
    for net, h in sorted(report["best_height"].items()):
        lines.append(m("highest", net=net, height=h))
    lines.append(f"{m('col_endpoint'):34} {m('col_net'):5} {m('col_status'):{sw}} {m('col_ms'):>7} "
                 f"{m('col_height'):>9} {m('col_lag'):>6}  {m('col_server')}")
    for r in report["endpoints"]:
        status = statuses["ok"] if not r["problems"] else (statuses["down"] if not r["ok"] else statuses["problem"])
        ms = f"{r['latency_ms']:.0f}" if r["latency_ms"] is not None else "-"
        height = str(r["block_height"]) if r["block_height"] is not None else "-"
        lag = str(r["lag"]) if r["lag"] is not None else "-"
        server = " ".join(x for x in (r["vendor"], r["version"]) if x) or (r["error"] or "")
        lines.append(f"{r['endpoint']:34} {r['network']:5} {status:{sw}} {ms:>7} {height:>9} {lag:>6}  {server}")
        if r["ok"] and r["problems"]:
            lines.append("    " + m("problem", text=_problem_text(r, report["max_lag"], lang)))
    bad = sum(bool(r["problems"]) for r in report["endpoints"])
    lines.append(m("healthy", ok=len(report["endpoints"]) - bad, total=len(report["endpoints"])))
    return "\n".join(lines)


def to_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2)


__all__ = ["DEFAULT_ENDPOINTS", "Endpoint", "ProbeError", "Result", "assess", "decode_lightd_info",
           "format_report", "get_lightd_info", "probe", "run_once"]
