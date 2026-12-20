"""A Model Context Protocol server (stdio) with four tools: ``check_payment_request``, ``check_transaction``, ``check_refund``, ``keyscan``.

Run by the agent host, not by the model: ``python -m zip321 mcp --policy policy.json --ufvk payer.ufvk.txt``.
The policy, the state file and the payer's viewing key are fixed on the command line, so nothing
the model writes into a tool call can change who may be paid, how much, or which key checks the
transaction. ``check_payment_request`` reads the link before paying (zip321/guard.py);
``check_transaction`` reads the transaction the wallet built from it, before it is broadcast
(zip321/txcheck.py); ``check_refund`` reads a refund the customer is owed, with the customer's viewing key
(zip321/refund.py); ``keyscan`` lets a coding agent check a file, a directory or a snippet for Zcash seed phrases and
keys before it commits or pastes them (zip321/keyscan.py), confined to the directory the host gave with
``--keyscan-root``. Each tool is listed only when the host gave what it needs. Standard library only.

Transport: MCP stdio, one JSON-RPC 2.0 message per line on stdin, replies on stdout,
logs on stderr. Methods: ``initialize``, ``notifications/initialized``, ``ping``,
``tools/list``, ``tools/call``. No API keys. The only network access: ``check_refund`` given a txid reads that
transaction from a lightwalletd server (read-only; only the txid is sent, never a key).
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


REFUND_TOOL = {
    "name": "check_refund",
    "title": "Check that a Zcash refund arrived",
    "description": (
        "Call this when a provider (swap, exchange, shop) says it sent a refund. Give the refund request (a zcash: link with "
        "the refund address, amount and memo) and the refund txid (or the raw transaction hex). Opens the outputs with the "
        "customer's viewing key (fixed by the owner) and returns REFUNDED, SHORT, WRONG_ADDRESS, NOT_FOUND or PENDING, the "
        "amount received, the difference, and support.ask_provider: what to ask the provider. Only REFUNDED closes the case."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "uri": {"type": "string", "description": "the refund request: zcash: link with the refund address, amount, memo"},
            "txid": {"type": "string", "description": "the refund txid the provider gave (looked up on lightwalletd)"},
            "tx_hex": {"type": "string", "description": "the raw refund transaction instead of a lookup"},
            "confirmations": {"type": "integer", "minimum": 0, "description": "with tx_hex: its confirmations"},
        },
        "required": ["uri"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": True},
}


KEYSCAN_TOOL = {
    "name": "keyscan",
    "title": "Find Zcash seed phrases and keys before they are committed",
    "description": (
        "Call this BEFORE committing, pushing, pasting into an issue or sending a file or snippet that may hold wallet "
        "material. Give a path (relative to the project root the owner fixed) or the text itself. Finds BIP 39 seed "
        "phrases (checksum checked), Sapling spending keys, Unified/Sapling viewing keys, xprv/tprv, WIF and Sprout keys "
        "(checksums checked), the same wrapped in base64 or hex, and wallet files; with history=true also every blob in "
        "git history. Returns verdict CLEAN or LEAKS and, per finding, file, line, kind and a fingerprint; the key itself "
        "is never returned. On LEAKS do not commit or send, remove the secret and tell the owner (a key already pushed "
        "must be treated as spent: move the funds)."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "file or directory relative to the project root (default: the root)"},
            "text": {"type": "string", "description": "scan this text instead of files (a snippet, a diff, a message)"},
            "history": {"type": "boolean", "description": "with a path in a git repository: also scan every blob in its history"},
        },
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
}


def _error(id_, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


class Server:
    def __init__(self, guard: Guard | None, ufvk: str | None = None, own_addresses: tuple[str, ...] = (),
                 refund_ufvk: str | None = None, lightwalletd: str | None = None, fetch=None, keyscan_root: str | None = None):
        self.guard = guard
        self.ufvk = ufvk
        self.own_addresses = tuple(own_addresses)
        self.refund_ufvk = refund_ufvk
        self.lightwalletd = lightwalletd
        self._fetch = fetch
        self.keyscan_root = keyscan_root
        self.tools = (([TOOL] if guard is not None else []) + ([TX_TOOL] if ufvk else []) + ([REFUND_TOOL] if refund_ufvk else [])
                      + ([KEYSCAN_TOOL] if keyscan_root else []))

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
                    "Check every built transaction with check_transaction before broadcasting it." if self.ufvk else "",
                    "Check a refund a provider says it sent with check_refund; only REFUNDED closes the case." if self.refund_ufvk else "",
                    "Run keyscan on files or text before committing or sending them; on LEAKS do not." if self.keyscan_root else "") if x),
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
            if name == REFUND_TOOL["name"]:
                return self._check_refund(id_, params.get("arguments") or {})
            if name == KEYSCAN_TOOL["name"]:
                return self._keyscan(id_, params.get("arguments") or {})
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

    def _check_refund(self, id_, args) -> dict:
        from .refund import DEFAULT_LIGHTWALLETD, RefundInputError, check_refund, fetch
        from .txcheck import parse_ufvk

        def bad(text: str) -> dict:
            return {"jsonrpc": "2.0", "id": id_, "result": {"content": [{"type": "text", "text": text}], "isError": True}}

        props = REFUND_TOOL["inputSchema"]["properties"]
        if not (isinstance(args, dict) and set(args) <= set(props) and isinstance(args.get("uri"), str)
                and all(args.get(k) is None or isinstance(args[k], str) for k in ("txid", "tx_hex"))
                and (args.get("confirmations") is None or (isinstance(args["confirmations"], int)
                                                           and not isinstance(args["confirmations"], bool) and args["confirmations"] >= 0))
                and (args.get("txid") or args.get("tx_hex"))):
            return bad("arguments must be {\"uri\": string, \"txid\"?: string, \"tx_hex\"?: string, \"confirmations\"?: integer}, "
                       "with txid or tx_hex")
        txid, tx_hex, height, tip, source = args.get("txid"), args.get("tx_hex"), None, None, "tx_hex"
        if txid is not None and (len(txid) != 64 or any(c not in "0123456789abcdefABCDEF" for c in txid)):
            return bad("txid must be 64 hex characters")
        try:
            if tx_hex is None:
                from .monitor import Endpoint

                net = parse_ufvk(self.refund_ufvk).network
                ep = Endpoint.parse(self.lightwalletd) if self.lightwalletd else Endpoint(*DEFAULT_LIGHTWALLETD[net], net)
                tx_hex, height, tip = (self._fetch or fetch)(txid.lower(), ep.host, ep.port, ep.tls)
                source = f"lightwalletd {ep.name}"
            rep = check_refund(args["uri"], self.refund_ufvk, tx_hex=tx_hex, txid=txid and txid.lower(), height=height,
                               tip=tip, confirmations=args.get("confirmations"), source=source)
        except RefundInputError as exc:
            return bad(f"no verdict: {exc}")
        except Exception as exc:  # a failed lookup is no verdict, never REFUNDED
            return bad(f"no verdict: the lookup failed ({type(exc).__name__}: {exc})")
        out = rep.to_json()
        return {"jsonrpc": "2.0", "id": id_, "result": {
            "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
            "structuredContent": out,
            "isError": False,
        }}

    def _keyscan(self, id_, args) -> dict:
        import subprocess
        from pathlib import Path

        from .keyscan import keyscan, load_allow, scan_blob

        def bad(text: str) -> dict:
            return {"jsonrpc": "2.0", "id": id_, "result": {"content": [{"type": "text", "text": text}], "isError": True}}

        props = KEYSCAN_TOOL["inputSchema"]["properties"]
        if not (isinstance(args, dict) and set(args) <= set(props)
                and all(args.get(k) is None or isinstance(args[k], str) for k in ("path", "text"))
                and (args.get("history") is None or isinstance(args["history"], bool))
                and not (args.get("path") is not None and args.get("text") is not None)):
            return bad("arguments must be {\"path\"?: string, \"text\"?: string, \"history\"?: boolean}, not both path and text")
        root = Path(self.keyscan_root).resolve()
        if args.get("text") is not None:
            hits = scan_blob(args["text"].encode("utf-8"), "<text>")
            allow = load_allow(root)
            kept = [h for h in hits if h.fingerprint not in allow and h.fingerprint.rsplit(":", 1)[-1] not in allow]
            allowed, hits, scope = len(hits) - len(kept), kept, "text"
        else:
            target = (root / (args.get("path") or ".")).resolve()
            if target != root and root not in target.parents:
                return bad("no verdict: path is outside the project root the owner fixed")
            if not target.exists():
                return bad(f"no verdict: no such file or directory: {args.get('path')}")
            try:
                hits, allowed = keyscan(str(target), bool(args.get("history")))
            except (OSError, subprocess.CalledProcessError) as exc:
                return bad(f"no verdict: git history unreadable ({type(exc).__name__})")
            scope = "working tree and git history" if args.get("history") else "working tree"
        out = {
            "verdict": "LEAKS" if hits else "CLEAN",
            "scope": scope,
            "findings": [{"path": h.path, "line": h.line, "kind": h.kind, "fingerprint": h.fingerprint,
                          **({"commit": h.commit} if h.commit else {})} for h in hits],
            "allowlisted": allowed,
        }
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
         own_addresses: tuple[str, ...] = (), refund_ufvk: str | None = None, lightwalletd: str | None = None,
         keyscan_root: str | None = None) -> int:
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
    if refund_ufvk:
        from .txcheck import parse_ufvk

        keys = parse_ufvk(refund_ufvk)
        print(f"zip321-guard: check_refund with a {keys.network} viewing key", file=sys.stderr)
    if keyscan_root:
        import os

        if not os.path.isdir(keyscan_root):
            raise ValueError(f"--keyscan-root is not a directory: {keyscan_root}")
        print(f"zip321-guard: keyscan confined to {os.path.abspath(keyscan_root)}", file=sys.stderr)
    Server(guard, ufvk, own_addresses, refund_ufvk, lightwalletd, keyscan_root=keyscan_root).serve(sys.stdin, sys.stdout)
    return 0
