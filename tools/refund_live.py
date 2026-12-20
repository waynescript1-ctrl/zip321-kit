"""Live run of `zip321 refund-check` on Zcash testnet: three real refunds, each checked by txid.

The provider is a testnet zecd wallet (the donor wallet of this machine, z_sendmany). The customer is a
second wallet whose viewing key is public (docs/live/refund-customer.ufvk.txt). Three refund requests,
three real transactions:

1. a full refund: the requested amount and memo to the requested address        -> REFUNDED
2. a short refund: less than the request                                         -> SHORT
3. a refund to another wallet's address                                          -> NOT_FOUND with the customer's
   key alone (nothing reaches it), WRONG_ADDRESS with the provider's viewing key (its OVK shows where it went)

Right after the first broadcast, the same check answers PENDING (mempool / not enough confirmations).
Each check is the real command, `python -m zip321 refund-check --txid ...`, which reads the transaction
from the public lightwalletd testnet.zec.rocks. The raw transactions are saved to docs/live/refund-live.json
so the tests replay them offline.

    python tools/refund_live.py --wallet-url http://127.0.0.1:18242/ --env-file PATH \\
        --to utest1...customer --wrong-to utest1...someone-else --log docs/runs/refund-check-2026-12-20.txt

The RPC password comes from ZECD_RPC_PASSWORD or --env-file and is never printed. Testnet only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from mcp_agent import Zecd  # noqa: E402

from zip321.refund import fetch  # noqa: E402
from zip321.uri import Payment, build, format_amount  # noqa: E402

CUSTOMER = "docs/live/refund-customer.ufvk.txt"
PROVIDER = "docs/live/refund-provider.ufvk.txt"
LOG: list[str] = []


def log(line: str = "") -> None:
    print(line, flush=True)
    LOG.append(line)


def check(uri: str, txid: str, provider: bool = False, customer: str = CUSTOMER) -> dict:
    cmd = [sys.executable, "-m", "zip321", "refund-check", "--request", uri, "--txid", txid, "--ufvk", "@" + customer]
    if provider:
        cmd += ["--provider-ufvk", "@" + PROVIDER]
    shown = " ".join(c if not any(x in c for x in " &?") else f"\"{c}\"" for c in cmd[1:])
    log(f"$ python {shown}")
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    for line in r.stdout.splitlines():
        log("  " + line)
    log(f"  exit {r.returncode}")
    j = subprocess.run(cmd + ["--json"], capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    return json.loads(j.stdout)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wallet-url", default="http://127.0.0.1:18242/")
    ap.add_argument("--env-file")
    ap.add_argument("--to", required=True, help="the customer's refund address")
    ap.add_argument("--wrong-to", required=True, help="an address that is NOT the customer's")
    ap.add_argument("--amount-zat", type=int, default=30000)
    ap.add_argument("--short-zat", type=int, default=25000)
    ap.add_argument("--log", required=True)
    ap.add_argument("--record", default=str(ROOT / "docs" / "live" / "refund-live.json"))
    a = ap.parse_args()
    provider = Zecd(a.wallet_url, a.env_file)
    day = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    log(f"# zip321 refund-check live run, Zcash testnet, {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    log("# provider: testnet zecd wallet (z_sendmany); customer: the wallet of docs/live/refund-customer.ufvk.txt")
    log("# lookups: python -m zip321 refund-check --txid (public lightwalletd testnet.zec.rocks, read-only)")
    log()
    cases = [("full", "R-1", a.to, a.amount_zat), ("short", "R-2", a.to, a.short_zat), ("wrong", "R-3", a.wrong_to, a.amount_zat)]
    rows = []
    for name, order, to, pay_zat in cases:
        memo = f"refund {order} zip321-kit {day}"
        uri = build(Payment(address=a.to, amount_zat=a.amount_zat, memo=memo.encode()), network="test")
        log(f"## {order} ({name}): request {format_amount(a.amount_zat)} ZEC to the customer, memo {memo!r}")
        log(f"#   request: {uri}")
        log(f"#   provider pays {format_amount(pay_zat)} ZEC to {to[:16]}...{to[-8:]}" + ("  (the customer's address)" if to == a.to else "  (NOT the customer)"))
        txid = provider.pay(to, pay_zat, memo.encode().hex(), log)
        log(f"  sent: txid {txid}")
        rows.append({"case": name, "order": order, "uri": uri, "paid_to": to, "paid_zat": pay_zat, "txid": txid})
        if name == "full":
            log("  checked at once, before it is mined:")
            rows[-1]["at_once"] = check(uri, txid)["verdict"]
        log()

    log("## waiting for 3 confirmations of every refund")
    for _ in range(80):
        heights = []
        for r in rows:
            _hex, h, tip = fetch(r["txid"])
            heights.append((h or 0, tip))
        if all(h and tip - h + 1 >= 3 for h, tip in heights):
            break
        time.sleep(30)
    log(f"  tip {heights[0][1]}, heights {[h for h, _t in heights]}")
    log()
    for r in rows:
        log(f"## {r['order']} ({r['case']}) after confirmation")
        r["verdict"] = check(r["uri"], r["txid"])["verdict"]
        if r["case"] == "wrong":
            log("  the same check with the provider's viewing key (its OVK opens what it paid):")
            r["verdict_with_provider_key"] = check(r["uri"], r["txid"], provider=True)["verdict"]
        hexed, h, _tip = fetch(r["txid"])
        r["height"], r["tx"] = h, hexed
        log(f"  explorer: https://testnet.cipherscan.app/tx/{r['txid']}")
        log()
    Path(a.log).write_text("\n".join(LOG) + "\n", encoding="utf-8")
    Path(a.record).write_text(json.dumps({"what": "refund-check live run, Zcash testnet: three refunds, raw transactions "
                                          "from lightwalletd", "customer_ufvk": CUSTOMER, "provider_ufvk": PROVIDER,
                                          "refunds": rows}, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
