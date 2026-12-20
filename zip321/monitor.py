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
# Any of them can be checked with --endpoint. Three operators (zec.rocks, mysideoftheweb.com, stardust.rest)
# answer on mainnet; testnet has one (zec.rocks), so `--consensus` on testnet needs an explorer as second source.
DEFAULT_ENDPOINTS: tuple[tuple[str, int, str], ...] = (
    ("zec.rocks", 443, "main"),
    ("na.zec.rocks", 443, "main"),
    ("eu.zec.rocks", 443, "main"),
    ("ap.zec.rocks", 443, "main"),
    ("sa.zec.rocks", 443, "main"),
    ("zcash.mysideoftheweb.com", 9067, "main"),
    ("eu.zec.stardust.rest", 443, "main"),
    ("us.zec.stardust.rest", 443, "main"),
    ("testnet.zec.rocks", 443, "test"),
)

PREFACE = b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"
DATA, HEADERS, RST_STREAM, SETTINGS, PING, GOAWAY, WINDOW_UPDATE = 0x0, 0x1, 0x3, 0x4, 0x6, 0x7, 0x8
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


def request_bytes(host: str, tls: bool = True, path: str = SERVICE_PATH, message: bytes = b"") -> bytes:
    """Everything the client sends: preface, SETTINGS, HEADERS and one DATA frame (one gRPC message)."""
    block = hpack_literal([
        (":method", "POST"), (":scheme", "https" if tls else "http"), (":path", path),
        (":authority", host), ("content-type", "application/grpc"), ("te", "trailers"),
        ("user-agent", "zip321-kit-monitor"),
    ])
    return (PREFACE + frame(SETTINGS, 0, 0) + frame(HEADERS, END_HEADERS, 1, block)
            + frame(DATA, END_STREAM, 1, b"\x00" + struct.pack(">I", len(message)) + message))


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
            if payload:  # give the window back, so a reply over 64 KiB is not stalled
                inc = struct.pack(">I", len(payload))
                try:
                    send(frame(WINDOW_UPDATE, 0, 0, inc) + frame(WINDOW_UPDATE, 0, 1, inc))
                except OSError:  # best effort: a server that already sent everything may have closed
                    pass
        elif stream == 1 and ftype == HEADERS and flags & END_STREAM:
            return body


def grpc_call(host: str, port: int, path: str, message: bytes = b"", timeout: float = 10.0, tls: bool = True) -> bytes:
    """One unary gRPC call; returns the reply message bytes. Raises ProbeError or OSError."""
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
        sock.sendall(request_bytes(host, tls, path, message))
        body = read_reply(sock.recv, sock.sendall)
        return grpc_message(body)
    finally:
        raw.close()


def get_lightd_info(host: str, port: int, timeout: float = 10.0, tls: bool = True) -> dict:
    """One GetLightdInfo call. Raises ProbeError or OSError."""
    return decode_lightd_info(grpc_call(host, port, SERVICE_PATH, b"", timeout, tls))


# --- other read-only calls: GetLatestBlock, GetBlock, GetTransaction (service.proto) ---------------

RPC = "/cash.z.wallet.sdk.rpc.CompactTxStreamer/"


def _pb_varint(n: int) -> bytes:
    out = bytearray()
    while n >= 0x80:
        out.append(n & 0x7F | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def pb_fields(msg: bytes) -> dict[int, list]:
    """Every field of a protobuf message: number -> list of values (varints as int, the rest as bytes)."""
    out: dict[int, list] = {}
    i = 0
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
        out.setdefault(num, []).append(val)
    return out


def block_id(height: int) -> bytes:
    """BlockID {uint64 height = 1}."""
    return b"\x08" + _pb_varint(height)


def tx_filter(txid_hex: str) -> bytes:
    """TxFilter {bytes hash = 3}: the txid in the byte order lightwalletd expects (reversed from the display hex)."""
    raw = bytes.fromhex(txid_hex)
    if len(raw) != 32:
        raise ValueError("a txid is 32 bytes (64 hex)")
    return b"\x1a\x20" + raw[::-1]


def decode_block_id(msg: bytes) -> dict:
    f = pb_fields(msg)
    return {"height": f.get(1, [0])[0], "hash": f.get(2, [b""])[0][::-1].hex()}


def decode_compact_block(msg: bytes) -> dict:
    """CompactBlock: height (2), hash (3), prevHash (4), vtx (7, each CompactTx with hash 2); hashes as display hex."""
    f = pb_fields(msg)
    txids = []
    for vtx in f.get(7, []):
        h = pb_fields(vtx).get(2, [b""])[0]
        txids.append(h[::-1].hex())
    return {"height": f.get(2, [0])[0], "hash": f.get(3, [b""])[0][::-1].hex(),
            "prev_hash": f.get(4, [b""])[0][::-1].hex(), "txids": txids}


def get_latest_block(host: str, port: int, timeout: float = 10.0, tls: bool = True, call=None) -> dict:
    """GetLatestBlock(ChainSpec {}) -> {height, hash}."""
    return decode_block_id((call or grpc_call)(host, port, RPC + "GetLatestBlock", b"", timeout, tls))


def get_block(host: str, port: int, height: int, timeout: float = 10.0, tls: bool = True, call=None) -> dict:
    """GetBlock(BlockID {height}) -> the compact block's height, hash, previous hash and txids."""
    return decode_compact_block((call or grpc_call)(host, port, RPC + "GetBlock", block_id(height), timeout, tls))


def get_transaction(host: str, port: int, txid_hex: str, timeout: float = 10.0, tls: bool = True, call=None) -> dict:
    """GetTransaction(TxFilter {hash}) -> {height, size} of the raw transaction (RawTransaction data 1, height 2)."""
    f = pb_fields((call or grpc_call)(host, port, RPC + "GetTransaction", tx_filter(txid_hex), timeout, tls))
    data = f.get(1, [b""])[0]
    if not data:
        raise ProbeError("the server returned no transaction")
    return {"height": f.get(2, [0])[0], "size": len(data)}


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


# --- consensus across independent operators ---------------------------------------------------------

def operator_of(host: str) -> str:
    """The operator an endpoint belongs to, by registrable domain: na.zec.rocks and eu.zec.rocks are one operator."""
    parts = host.lower().rstrip(".").split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "net", "org", "ac", "gov", "edu"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def consensus_once(endpoints: list[Endpoint], timeout: float = 10.0, max_lag: int = 3, depth: int = 2,
                   explorers: dict[str, str] | None = None, call=None, fetch=None) -> dict:
    """Ask every endpoint for its tip, then for the block at one common height per network, and compare hashes.

    The common height is the lowest tip among endpoints within ``max_lag`` of the highest, minus ``depth``
    (so a block one server has just seen is not compared yet). Endpoints are grouped by operator
    (registrable domain); a network is in agreement when every answering endpoint gives the same hash. A
    different hash at the same height is a fork or a server on a stale branch; an endpoint more than
    ``max_lag`` behind is reported as stalled (or withholding blocks). ``explorers`` maps a network to a URL
    template with ``{height}`` that returns JSON with a ``hash`` field: a source that is not lightwalletd.
    """
    def tip(ep):
        try:
            return ep, get_latest_block(ep.host, ep.port, timeout, ep.tls, call=call), None
        except (OSError, ProbeError, ValueError) as exc:
            return ep, None, f"{type(exc).__name__}: {exc or type(exc).__name__}"

    with ThreadPoolExecutor(max_workers=max(1, len(endpoints))) as pool:
        tips = list(pool.map(tip, endpoints))
    nets: dict[str, dict] = {}
    for ep, t, err in tips:
        n = nets.setdefault(ep.network, {"endpoints": []})
        n["endpoints"].append({"endpoint": ep.name, "operator": operator_of(ep.host), "tip": t and t["height"],
                               "tip_hash": t and t["hash"], "error": err, "hash": None, "problems": [],
                               "behind_check": None})
    for net, n in nets.items():
        live = [e for e in n["endpoints"] if e["tip"] is not None]
        if not live:
            n.update(height=None, agree=False, operators=0, problems=["no endpoint answered"])
            continue
        top = max(e["tip"] for e in live)
        near = [e for e in live if top - e["tip"] <= max_lag]
        h = min(e["tip"] for e in near) - depth
        n["height"] = h

        def at(e):
            ep = next(x for x in endpoints if x.name == e["endpoint"] and x.network == net)
            if e["tip"] < h:
                return e, None, "behind the compared height"
            try:
                return e, get_block(ep.host, ep.port, h, timeout, ep.tls, call=call)["hash"], None
            except (OSError, ProbeError, ValueError) as exc:
                return e, None, f"{type(exc).__name__}: {exc}"

        with ThreadPoolExecutor(max_workers=max(1, len(live))) as pool:
            for e, hsh, err in pool.map(at, live):
                e["hash"] = hsh
                if err and e["tip"] >= h:
                    e["problems"].append(f"no block {h}: {err}")
        ref = next((x for x in endpoints if x.network == net and any(
            e["endpoint"] == x.name and e["hash"] for e in n["endpoints"])), None)
        for e in n["endpoints"]:
            if e["error"]:
                e["problems"].append("down")
            elif top - e["tip"] > max_lag:
                e["problems"].append(f"{top - e['tip']} blocks behind the highest tip: stalled or withholding blocks")
                if ref is not None and e["tip_hash"]:
                    try:  # same chain, only behind? Ask a server that is up to date for the lagging one's tip block.
                        theirs = get_block(ref.host, ref.port, e["tip"], timeout, ref.tls, call=call)["hash"]
                    except (OSError, ProbeError, ValueError) as exc:
                        e["behind_check"] = f"{ref.name}: {type(exc).__name__}: {exc}"
                    else:
                        same = theirs == e["tip_hash"]
                        e["behind_check"] = (f"its tip block {e['tip']} is {e['tip_hash'][:16]}…, {ref.name} has "
                                             + ("the same: same chain, only behind" if same else f"{theirs[:16]}…"))
                        if not same:
                            e["problems"].append(f"its tip block {e['tip']} is not the block {ref.name} has at that "
                                                 "height: another branch")
        if explorers and explorers.get(net):
            url = explorers[net].format(height=h)
            try:
                doc = (fetch or _fetch_json)(url, timeout)
                n["explorer"] = {"url": url, "hash": doc.get("hash") or doc.get("blockHash"), "error": None}
            except (OSError, ValueError) as exc:
                n["explorer"] = {"url": url, "hash": None, "error": f"{type(exc).__name__}: {exc}"}
        votes: dict[str, set] = {}
        for e in n["endpoints"]:
            if e["hash"]:
                votes.setdefault(e["hash"], set()).add(e["operator"])
        ex = n.get("explorer")
        if ex and ex["hash"]:
            votes.setdefault(ex["hash"], set()).add("explorer:" + url.split("/")[2])
        n["hashes"] = {k: sorted(v) for k, v in votes.items()}
        majority = max(votes, key=lambda k: len(votes[k])) if votes else None
        n["majority_hash"] = majority
        for e in n["endpoints"]:
            if e["hash"] and e["hash"] != majority:
                e["problems"].append(f"block {h} hash {e['hash'][:16]}… differs from {majority[:16]}… "
                                     f"({len(votes[majority])} operator(s)): fork or stale branch")
        ops = set().union(*votes.values()) if votes else set()
        n["operators"] = len(ops)
        n["agree"] = len(votes) == 1
        n["problems"] = [] if len(ops) >= 2 else [f"only {len(ops)} source answered at block {h}: "
                                                  "no independent confirmation (add --explorer or --endpoint)"]
        if len(votes) > 1:
            n["problems"].append(f"{len(votes)} different hashes at block {h}")
    ok = all(not n["problems"] and not any(e["problems"] for e in n["endpoints"]) for n in nets.values())
    return {"checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "max_lag": max_lag,
            "depth": depth, "ok": ok, "networks": nets}


def tx_consensus(endpoints: list[Endpoint], txid: str, timeout: float = 10.0, call=None) -> dict:
    """Ask every endpoint for one transaction (GetTransaction) and compare: the same raw bytes and the same height?

    This is the lookup refund-check and the live txcheck rely on. A server that does not have a transaction the
    others have (hiding it), returns other bytes, or another mined height is a problem. Agreement needs answers
    from two operators or more; "N of M agree" counts the endpoints that gave the majority answer."""
    import hashlib

    tx_filter(txid)  # a bad txid is a ValueError before anything is sent

    def one(ep):
        try:
            f = pb_fields((call or grpc_call)(ep.host, ep.port, RPC + "GetTransaction", tx_filter(txid), timeout, ep.tls))
        except ProbeError as exc:
            if "not a gRPC message" in str(exc):  # lightwalletd's NotFound is a trailers-only reply
                return ep, None, None
            return ep, None, f"ProbeError: {exc}"
        except (OSError, ValueError) as exc:
            return ep, None, f"{type(exc).__name__}: {exc or type(exc).__name__}"
        data = f.get(1, [b""])[0]
        if not data:
            return ep, None, None
        height = f.get(2, [0])[0]
        return ep, {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                    "height": 0 if height >= 2 ** 63 else height}, None

    with ThreadPoolExecutor(max_workers=max(1, len(endpoints))) as pool:
        got = list(pool.map(one, endpoints))
    rows, votes = [], {}
    for ep, ans, err in got:
        row = {"endpoint": ep.name, "network": ep.network, "operator": operator_of(ep.host), "error": err,
               "found": ans is not None, **(ans or {"sha256": None, "size": None, "height": None}), "problems": []}
        if err:
            row["problems"].append("down")
        elif ans is not None:
            votes.setdefault((ans["sha256"], ans["height"]), []).append(row)
        rows.append(row)
    majority = max(votes, key=lambda k: (len({r["operator"] for r in votes[k]}), len(votes[k]))) if votes else None
    agree = votes.get(majority, [])
    for r in rows:
        if r["error"]:
            continue
        if not r["found"]:
            r["problems"].append("does not have the transaction the others have" if votes else "not found")
        elif (r["sha256"], r["height"]) != majority:
            r["problems"].append("other bytes" if r["sha256"] != majority[0] else f"other height ({r['height']} vs {majority[1]})")
    answered = [r for r in rows if not r["error"]]
    ops = sorted({r["operator"] for r in agree})
    problems = []
    if not votes:
        problems.append("no endpoint has the transaction")
    elif len(ops) < 2:
        problems.append(f"only {len(ops)} operator has it: no independent confirmation")
    ok = not problems and not any(r["problems"] for r in rows)
    return {"checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "txid": txid, "ok": ok,
            "agree": len(agree), "answered": len(answered), "asked": len(rows), "operators": ops,
            "height": majority[1] if majority else None, "sha256": majority[0] if majority else None,
            "problems": problems, "endpoints": rows}


def format_tx_consensus(rep: dict) -> str:
    lines = [f"zip321 monitor --consensus --txid {rep['txid']}  {rep['checked_at']}",
             f"  {'endpoint':32} {'operator':22} {'height':>9} {'size':>6}  sha256 of the raw transaction"]
    for r in rep["endpoints"]:
        lines.append(f"  {r['endpoint']:32} {r['operator']:22} {str(r['height'] if r['height'] is not None else '-'):>9} "
                     f"{str(r['size'] or '-'):>6}  {r['sha256'] or ('-  (' + r['error'] + ')' if r['error'] else '-  (not found)')}")
        for p in r["problems"]:
            lines.append(f"      problem: {p}")
    for p in rep["problems"]:
        lines.append(f"  problem: {p}")
    lines.append(f"{rep['agree']} of {rep['asked']} endpoints agree ({rep['answered']} answered; operators: "
                 f"{', '.join(rep['operators']) or 'none'})")
    lines.append("AGREE: every answering server returns the same transaction at the same height" if rep["ok"]
                 else "PROBLEM: see above (exit 1)")
    return "\n".join(lines)


def _fetch_json(url: str, timeout: float) -> dict:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "zip321-kit", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - URL template given by the user
        return json.loads(r.read().decode("utf-8"))


def format_consensus(rep: dict) -> str:
    lines = [f"zip321 monitor --consensus  {rep['checked_at']}  max lag {rep['max_lag']}, compared {rep['depth']} "
             "blocks below the lowest near tip"]
    for net, n in sorted(rep["networks"].items()):
        lines.append(f"[{net}] block {n.get('height')}: {n.get('operators', 0)} independent source(s), "
                     + ("one hash" if n.get("agree") else f"{len(n.get('hashes', {}))} hashes"))
        lines.append(f"  {'endpoint':32} {'operator':22} {'tip':>9}  hash at {n.get('height')}")
        for e in n["endpoints"]:
            hsh = e["hash"] or "-"
            lines.append(f"  {e['endpoint']:32} {e['operator']:22} {str(e['tip'] or '-'):>9}  {hsh}"
                         + (f"  ({e['error']})" if e["error"] else ""))
            for p in e["problems"]:
                lines.append(f"      problem: {p}")
            if e.get("behind_check"):
                lines.append(f"      checked: {e['behind_check']}")
        ex = n.get("explorer")
        if ex:
            lines.append(f"  {'explorer ' + ex['url'].split('/')[2]:55} {' ':>9}  {ex['hash'] or ex['error']}")
        for p in n.get("problems", []):
            lines.append(f"  problem: {p}")
    lines.append("AGREE: every answering server gives the same block hash" if rep["ok"]
                 else "PROBLEM: see above (exit 1)")
    return "\n".join(lines)


__all__ = ["DEFAULT_ENDPOINTS", "Endpoint", "ProbeError", "Result", "assess", "consensus_once", "decode_lightd_info",
           "format_consensus", "format_tx_consensus", "tx_consensus", "format_report", "get_block", "get_latest_block", "get_lightd_info", "get_transaction",
           "grpc_call", "operator_of", "probe", "run_once"]
