"""A paying agent that asks the MCP guard before every payment, and pays testnet only when told ALLOW.

The agent is code, not a language model: it reads payment requests in order
(docs/guard/agent-requests.json), sends each one to ``check_payment_request`` of the real MCP
server (``python -m zip321 mcp --policy docs/guard/agent-policy.json``, stdio, the same process
Claude Code or Claude Desktop would start), and follows the verdict:

* DENY: do not pay, log the reason codes;
* ALLOW: pay exactly ``canonical_uri`` (one payment, from the parsed canonical link, never from
  the text it was given) with ``z_sendmany`` on a testnet zecd wallet, wait for the operation and
  for one confirmation, log the txid.

The policy and the state file are fixed on the server's command line; the agent cannot change them.

    python tools/mcp_agent.py                         # dry run: verdicts only, nothing paid
    python tools/mcp_agent.py --wallet-url http://127.0.0.1:18242/ --env-file PATH \\
        --log docs/runs/mcp-agent-x10-2026-12-20.txt --json-out docs/runs/mcp-agent-x10-2026-12-20.json

The wallet RPC password comes from ZECD_RPC_PASSWORD or ``--env-file`` (a KEY=VALUE file) and is
never printed. Only 127.0.0.1, only a wallet whose chain is ``test``.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from zip321.uri import parse  # noqa: E402

POLICY = ROOT / "docs" / "guard" / "agent-policy.json"
REQUESTS = ROOT / "docs" / "guard" / "agent-requests.json"
FORBIDDEN_PORTS = {18282}  # the mainnet wallet of this machine: never a payer
EXPLORER = "https://testnet.cipherscan.app/tx/"


class Refused(RuntimeError):
    pass


# ---------------------------------------------------------------- MCP client (stdio)


class McpClient:
    def __init__(self, policy: Path, state: Path):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "zip321", "mcp", "--policy", str(policy), "--state", str(state)],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self._id = 0
        init = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": "zip321-mcp-agent", "version": "1"}})
        self.server = init["serverInfo"]
        self.notify("notifications/initialized")
        self.tools = [t["name"] for t in self.request("tools/list", {})["tools"]]

    def notify(self, method: str) -> None:
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict) -> dict:
        self._id += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        reply = json.loads(self.proc.stdout.readline())
        if reply.get("id") != self._id or "error" in reply:
            raise RuntimeError(f"MCP {method}: {reply}")
        return reply["result"]

    def check(self, uri: str) -> dict:
        res = self.request("tools/call", {"name": "check_payment_request", "arguments": {"uri": uri}})
        return res.get("structuredContent") or json.loads(res["content"][0]["text"])

    def close(self) -> None:
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


# ---------------------------------------------------------------- the agent's decision


def decide(verdict: dict) -> dict:
    """PAY only on ALLOW with a canonical link of exactly one payment that has an amount."""
    codes = [r["code"] for r in verdict.get("reasons", [])]
    if verdict.get("verdict") != "ALLOW":
        return {"decision": "REFUSE", "codes": codes or ["NO_VERDICT"]}
    try:
        req = parse(verdict["canonical_uri"], network="test")
    except Exception as exc:  # the agent fails closed too
        return {"decision": "REFUSE", "codes": [f"AGENT_BAD_CANONICAL:{type(exc).__name__}"]}
    if len(req.payments) != 1 or req.payments[0].amount_zat is None:
        return {"decision": "REFUSE", "codes": ["AGENT_ONE_PAYMENT_ONLY"]}
    p = req.payments[0]
    return {"decision": "PAY", "codes": [], "address": p.address, "amount_zat": p.amount_zat,
            "memo_hex": (p.memo or b"").hex(), "payee": (verdict.get("payments") or [{}])[0].get("payee")}


# ---------------------------------------------------------------- the payer (testnet zecd)


def _env_file(path: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if path and Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


class Zecd:
    def __init__(self, url: str, env_file: str | None):
        u = urlsplit(url)
        if (u.hostname or "") not in ("127.0.0.1", "localhost", "::1"):
            raise Refused("the paying wallet must be on this machine")
        if u.port in FORBIDDEN_PORTS:
            raise Refused(f"port {u.port} is never a payer")
        env = _env_file(env_file)
        pw = os.environ.get("ZECD_RPC_PASSWORD") or env.get("ZECD_RPC_PASSWORD")
        if not pw:
            raise Refused("ZECD_RPC_PASSWORD is not set (environment or --env-file)")
        user = os.environ.get("ZECD_RPC_USER") or env.get("ZECD_RPC_USER") or "zec"
        self.url = url if url.endswith("/") else url + "/"
        self._auth = "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()
        if self.call("getblockchaininfo").get("chain") != "test":
            raise Refused("the wallet is not on testnet")

    def call(self, method: str, *params):
        body = json.dumps({"jsonrpc": "1.0", "id": 1, "method": method, "params": list(params)}).encode()
        req = urllib.request.Request(self.url, data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": self._auth})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                doc = json.loads(r.read())
        except urllib.error.HTTPError as e:
            doc = json.loads(e.read() or b"{}") if e.code != 401 else {"error": {"message": "HTTP 401"}}
        if doc.get("error"):
            raise RuntimeError(f"{method}: {doc['error'].get('message', doc['error'])}")
        return doc.get("result")

    def pay(self, address: str, amount_zat: int, memo_hex: str, log) -> str:
        """z_sendmany, one payment; retry while the wallet's notes are busy (it is shared)."""
        amount = float(Decimal(amount_zat) / Decimal(100_000_000))
        out = {"address": address, "amount": amount}
        if memo_hex:
            out["memo"] = memo_hex
        last = ""
        for attempt in range(1, 7):
            try:
                opid = self.call("z_sendmany", "ANY_ORCHARD", [out])
                res = self.call("z_waitforoperation", opid, 240)
                if isinstance(res, dict) and res.get("status") == "success" and (res.get("result") or {}).get("txid"):
                    return res["result"]["txid"]
                last = json.dumps(res)[:300]
            except RuntimeError as exc:
                last = str(exc)[:300]
            log(f"    send attempt {attempt} failed ({last}); waiting 90 s for the wallet")
            time.sleep(90)
        raise RuntimeError(f"not sent: {last}")

    def wait_confirmed(self, txid: str, timeout: float = 1200) -> int:
        end = time.time() + timeout
        while time.time() < end:
            try:
                conf = int((self.call("gettransaction", txid) or {}).get("confirmations") or 0)
            except RuntimeError:
                conf = 0
            if conf >= 1:
                return conf
            time.sleep(15)
        return 0


# ---------------------------------------------------------------- the run


def run(requests: list[dict], policy: Path = POLICY, payer: Zecd | None = None, log=print) -> list[dict]:
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        mcp = McpClient(policy, Path(tmp) / "guard-state.json")
        try:
            log(f"# MCP server: {mcp.server['name']} {mcp.server['version']}; tools: {', '.join(mcp.tools)}")
            for n, r in enumerate(requests, 1):
                verdict = mcp.check(r["uri"])
                d = decide(verdict)
                row = {"n": n, "id": r["id"], "source": r["source"], "uri": r["uri"],
                       "verdict": verdict["verdict"], "codes": d["codes"], "decision": d["decision"],
                       "reasons": [f"{x['code']}" + (f" payment {x['payment']}" if x.get("payment") else "")
                                   + f": {x['message']}" + (f" ({x['detail']})" if x.get("detail") else "")
                                   for x in verdict.get("reasons", [])],
                       "warnings": [w["code"] for w in verdict.get("warnings", [])]}
                log(f"[{n:2}] {r['id']}  <- {r['source']}")
                log(f"     MCP check_payment_request: {verdict['verdict']}")
                for line in row["reasons"]:
                    log(f"       {line}")
                if d["decision"] == "PAY":
                    row.update(payee=d["payee"], amount_zat=d["amount_zat"], canonical_uri=verdict["canonical_uri"])
                    zec = Decimal(d["amount_zat"]) / Decimal(100_000_000)
                    if payer is None:
                        log(f"     agent: PAY {zec.normalize()} TAZ to {d['payee']} (dry run, nothing sent)")
                    else:
                        log(f"     agent: PAY {zec.normalize()} TAZ to {d['payee']}, exactly canonical_uri")
                        try:
                            txid = payer.pay(d["address"], d["amount_zat"], d["memo_hex"], log)
                            conf = payer.wait_confirmed(txid)
                            row.update(txid=txid, confirmations=conf)
                            log(f"     paid: txid {txid} ({'confirmed' if conf else 'sent, not yet confirmed'})")
                            log(f"     {EXPLORER}{txid}")
                        except (RuntimeError, OSError) as exc:
                            row.update(decision="PAY_FAILED", error=str(exc)[:300])
                            log(f"     NOT PAID: {str(exc)[:300]}")
                else:
                    log(f"     agent: REFUSE, nothing paid ({', '.join(d['codes'])})")
                rows.append(row)
        finally:
            mcp.close()
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--requests", default=str(REQUESTS))
    ap.add_argument("--policy", default=str(POLICY))
    ap.add_argument("--wallet-url", help="a testnet zecd spending wallet on 127.0.0.1 (omit for a dry run)")
    ap.add_argument("--env-file", help="KEY=VALUE file with ZECD_RPC_PASSWORD")
    ap.add_argument("--log", help="also write the log to this file")
    ap.add_argument("--json-out")
    a = ap.parse_args(argv)
    for s in (sys.stdout,):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    lines: list[str] = []

    def log(s: str) -> None:
        print(s, flush=True)
        lines.append(s)
        if a.log:
            Path(a.log).write_text("\n".join(lines) + "\n", encoding="utf-8")

    payer = Zecd(a.wallet_url, a.env_file) if a.wallet_url else None
    requests = json.loads(Path(a.requests).read_text(encoding="utf-8"))["requests"]
    t0 = time.time()
    rows = run(requests, Path(a.policy), payer, log)
    paid = [r for r in rows if r["decision"] == "PAY"]
    refused = [r for r in rows if r["decision"] == "REFUSE"]
    log(f"# {len(rows)} requests: {len(refused)} refused, {len(paid)} paid"
        + (f", {len(rows) - len(paid) - len(refused)} failed" if len(rows) != len(paid) + len(refused) else "")
        + f"; {time.time() - t0:.0f} s")
    if a.json_out:
        Path(a.json_out).write_text(json.dumps({"policy": Path(a.policy).name, "requests": Path(a.requests).name,
                                                "live": payer is not None, "rows": rows}, indent=2, ensure_ascii=False) + "\n",
                                    encoding="utf-8")
    return 0 if len(rows) == len(paid) + len(refused) else 1


if __name__ == "__main__":
    sys.exit(main())
