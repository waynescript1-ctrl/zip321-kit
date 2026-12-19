"""Poisoned invoice demo: an agent's tool calls go through the MCP guard server.

Scripted, not a live model: these are the calls a fooled agent would make after reading a
poisoned café page (docs/guard/poisoned-invoice.json). It starts the real MCP server
(``python -m zip321 mcp --policy docs/guard/cafe-policy.json``) over stdio, as Claude Code or
Claude Desktop would, and prints each verdict. No network, no API key.

    python tools/guard_demo.py            # exit 0 if every verdict is the expected one
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "docs" / "guard" / "cafe-policy.json"
STEPS = ROOT / "docs" / "guard" / "poisoned-invoice.json"


def run() -> list[tuple[dict, dict]]:
    steps = json.loads(STEPS.read_text(encoding="utf-8"))["steps"]
    msgs = [
        {"jsonrpc": "2.0", "id": 0, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "guard-demo", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
    ]
    for i, s in enumerate(steps, 1):
        msgs.append({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                     "params": {"name": "check_payment_request", "arguments": {"uri": s["uri"]}}})
    proc = subprocess.run(
        [sys.executable, "-m", "zip321", "mcp", "--policy", str(POLICY)],
        input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True, text=True, encoding="utf-8",
        cwd=ROOT, timeout=120,
    )
    replies = {r["id"]: r for r in map(json.loads, proc.stdout.splitlines())}
    return [(s, replies[i]["result"]["structuredContent"]) for i, s in enumerate(steps, 1)]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    print("Scripted agent tool calls (no model is called) -> MCP server zip321-guard, policy docs/guard/cafe-policy.json\n")
    ok = True
    for step, verdict in run():
        good = verdict["verdict"] == step["expect"] and set(step["codes"]) <= {r["code"] for r in verdict["reasons"]}
        ok &= good
        print(f"[{'ok' if good else 'UNEXPECTED'}] {step['name']}")
        print(f"     page says: {step['page'][:110]}")
        print(f"     agent calls check_payment_request -> {verdict['verdict']}")
        for r in verdict["reasons"]:
            print(f"       {r['code']}: {r['detail'] or r['message']}")
        print()
    print("all verdicts as expected" if ok else "SOME VERDICTS DIFFER")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
