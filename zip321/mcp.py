"""A Model Context Protocol server (stdio) with one tool, ``check_payment_request``.

Run by the agent host, not by the model: ``python -m zip321 mcp --policy policy.json``.
The policy and the state file are fixed on the command line, so nothing the model writes
into a tool call can change who may be paid or how much. Standard library only.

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


def _error(id_, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


class Server:
    def __init__(self, guard: Guard):
        self.guard = guard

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
                "instructions": "Check every zcash: payment link with check_payment_request before paying it.",
            }}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": id_, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": id_, "result": {"tools": [TOOL]}}
        if method == "tools/call":
            if not isinstance(params, dict) or params.get("name") != TOOL["name"]:
                return _error(id_, -32602, "unknown tool")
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


def main(policy_path: str, state_path: str | None = None) -> int:
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    policy = Policy.load(policy_path)
    print(f"zip321-guard: policy {policy_path}, {len(policy.payees)} payee(s), network {policy.network}", file=sys.stderr)
    Server(Guard(policy, state_path)).serve(sys.stdin, sys.stdout)
    return 0
