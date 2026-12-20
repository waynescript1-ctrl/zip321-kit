"""A Model Context Protocol server (stdio) with two tools: ``check_payment_request`` and ``check_transaction``.

Run by the agent host, not by the model: ``python -m zip321 mcp --policy policy.json --ufvk payer.ufvk.txt``.
The policy, the state file and the payer's viewing key are fixed on the command line, so nothing
the model writes into a tool call can change who may be paid, how much, or which key checks the
transaction. ``check_payment_request`` reads the link before paying (zip321/guard.py);
``check_transaction`` reads the transaction the wallet built from it, before it is broadcast
(zip321/txcheck.py). Each tool is listed only when the host gave what it needs. Standard library only.

Transport: MCP stdio, one JSON-RPC 2.0 message per line on stdin, replies on stdout,
logs on stderr. Methods: ``initialize``, ``notifications/initialized``, ``ping``,
``tools/list``, ``tools/call``. No network access, no API keys.
"""

from __future__ import annotations

import json
import sys
from typing import IO

from . import __version__
from .guard import Guard, Policy
from .txcheck import check_transaction

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
TOOL = {
    "name": "check_payment_request",
    "title": "Check a Zcash payment request",
    "description": (
        "Call this BEFORE paying any zcash: payment link (ZIP 321). Returns verdict ALLOW or DENY with reasons, "
        "from the owner's policy: allowlisted payees (matched by receiver), lookalike addresses, de-shielding, "
        "extra recipients, limits per payment and per day, seed phrases or keys in the memo, replays. "
        "On DENY do not pay and tell the owner the reasons. On ALLOW pay exactly canonical_uri. "
        "The policy is set by the owner and cannot be changed from here."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "uri": {"type": "string", "description": "the zcash: payment link exactly as received"},
            "record": {"type": "boolean", "description": "remember an allowed payment for daily limits and replay (default true)"},
        },
        "required": ["uri"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
}

TX_TOOL = {
    "name": "check_transaction",
    "title": "Check a built Zcash transaction before broadcast",
    "description": (
        "Call this AFTER the wallet built (and signed) the transaction for a zcash: payment link and BEFORE it is "
        "broadcast. Give the raw transaction hex and the same link. Opens the outputs with the payer's viewing key "
        "(fixed by the owner) and returns MATCH or MISMATCH with reasons: recipient, amount and memo of each payment, "
        "outputs that are neither a payment nor change, outputs no key opens, network, and the ZIP 317 fee. "
        "On MISMATCH do not broadcast and tell the owner the reasons."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "tx_hex": {"type": "string", "description": "the raw transaction (v5 or v6) as hex, not yet broadcast"},
            "uri": {"type": "string", "description": "the zcash: payment link the transaction is meant to pay"},
            "spent_zat": {"type": "integer", "minimum": 0, "description": "total value of the shielded notes it spends, from the wallet (proves padding outputs carry 0)"},
            "transparent_in_zat": {"type": "integer", "minimum": 0, "description": "total value of its transparent inputs, if any"},
        },
        "required": ["tx_hex", "uri"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
}


def _error(id_, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


class Server:
    def __init__(self, guard: Guard | None, ufvk: str | None = None, own_addresses: tuple[str, ...] = ()):
        self.guard = guard
        self.ufvk = ufvk
        self.own_addresses = tuple(own_addresses)
        self.tools = ([TOOL] if guard is not None else []) + ([TX_TOOL] if ufvk else [])

    def handle(self, msg) -> dict | None:
        """One JSON-RPC message in, the reply out (None for a notification)."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "invalid request")
        method, id_ = msg["method"], msg.get("id")
        params = msg.get("params") or {}
        if "id" not in msg:
            return None  # notifications (initialized, cancelled ...) need no reply
        if method == "initialize":
            asked = params.get("protocolVersion") if isinstance(params, dict) else None
            version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
            return {"jsonrpc": "2.0", "id": id_, "result": {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "zip321-guard", "version": __version__},
                "instructions": " ".join(x for x in (
                    "Check every zcash: payment link with check_payment_request before paying it." if self.guard else "",
                    "Check every built transaction with check_transaction before broadcasting it." if self.ufvk else "") if x),
            }}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": id_, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": id_, "result": {"tools": self.tools}}
        if method == "tools/call":
            name = params.get("name") if isinstance(params, dict) else None
            if name not in [t["name"] for t in self.tools]:
                return _error(id_, -32602, "unknown tool")
            if name == TX_TOOL["name"]:
                return self._check_transaction(id_, params.get("arguments") or {})
            args = params.get("arguments") or {}
            uri = args.get("uri") if isinstance(args, dict) else None
            record = args.get("record", True) if isinstance(args, dict) else True
            if not isinstance(uri, str) or not isinstance(record, bool):
                return {"jsonrpc": "2.0", "id": id_, "result": {
                    "content": [{"type": "text", "text": "DENY: arguments must be {\"uri\": string, \"record\": boolean}"}],
                    "isError": True}}
            verdict = self.guard.check(uri, record=record)
            out = verdict.to_json()
            return {"jsonrpc": "2.0", "id": id_, "result": {
                "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
                "structuredContent": out,
                "isError": False,
            }}
        return _error(id_, -32601, f"method not found: {method}")

    def _check_transaction(self, id_, args) -> dict:
        ok = isinstance(args, dict) and isinstance(args.get("tx_hex"), str) and isinstance(args.get("uri"), str) and set(args) <= set(
            TX_TOOL["inputSchema"]["properties"]) and all(
            args.get(k) is None or (isinstance(args[k], int) and not isinstance(args[k], bool) and args[k] >= 0)
            for k in ("spent_zat", "transparent_in_zat"))
        if not ok:
            return {"jsonrpc": "2.0", "id": id_, "result": {
                "content": [{"type": "text", "text": "MISMATCH: arguments must be {\"tx_hex\": string, \"uri\": string, "
                                                     "\"spent_zat\"?: integer, \"transparent_in_zat\"?: integer}"}],
                "isError": True}}
        rep = check_transaction(args["tx_hex"], args["uri"], self.ufvk, spent_zat=args.get("spent_zat"),
                                transparent_in_zat=args.get("transparent_in_zat"), own_addresses=self.own_addresses)
        out = rep.to_json()
        return {"jsonrpc": "2.0", "id": id_, "result": {
            "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
            "structuredContent": out,
            "isError": False,
        }}

    def serve(self, stdin: IO[str], stdout: IO[str]) -> None:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                reply = _error(None, -32700, "parse error")
            else:
                if isinstance(msg, list):  # a batch (older protocol versions)
                    replies = [r for r in (self.handle(m) for m in msg) if r is not None]
                    reply = replies or None
                else:
                    reply = self.handle(msg)
            if reply is not None:
                stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
                stdout.flush()


def main(policy_path: str | None, state_path: str | None = None, ufvk: str | None = None,
         own_addresses: tuple[str, ...] = ()) -> int:
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    guard = None
    if policy_path:
        policy = Policy.load(policy_path)
        print(f"zip321-guard: policy {policy_path}, {len(policy.payees)} payee(s), network {policy.network}", file=sys.stderr)
        guard = Guard(policy, state_path)
    if ufvk:
        from .txcheck import parse_ufvk

        keys = parse_ufvk(ufvk)  # ValueError: refuse to start with an unusable key
        print(f"zip321-guard: check_transaction with a {keys.network} viewing key", file=sys.stderr)
    Server(guard, ufvk, own_addresses).serve(sys.stdin, sys.stdout)
    return 0
