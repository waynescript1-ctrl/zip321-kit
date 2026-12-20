"""Live run of `zip321 refund-check` on a Sapling refund, Zcash testnet: one real transaction, checked by txid.

The provider is the testnet zecd wallet of tools/refund_live.py (z_sendmany). The customer is the kit's own
receiving wallet, whose viewing key is public (docs/live/kitrecv.ufvk.txt); its Sapling address comes from the
wallet itself (`z_getaddressforaccount 0 ["sapling"]`), so the address is not derived by the code under test.
The refund request names the plain Sapling address (ztestsapling1...).

Status on 2026-12-20: the send is refused by the provider's wallet. From NU8 activation a transaction with Sapling
outputs may spend only Sapling funds, and the wallets of this machine hold Ironwood notes only
(docs/runs/refund-check-sapling-2026-12-20.txt). The script runs as is once the provider holds Sapling notes.

    python tools/refund_sapling_live.py --wallet-url http://127.0.0.1:18242/ --customer-url http://127.0.0.1:18322/ \\
        --env-file PATH --log docs/runs/refund-check-sapling-2026-12-20.txt

The RPC password comes from ZECD_RPC_PASSWORD or --env-file and is never printed. Testnet only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import refund_live  # noqa: E402
from mcp_agent import Zecd  # noqa: E402
from refund_live import LOG, PROVIDER, check, log  # noqa: E402

from zip321.address import encode_sapling  # noqa: E402
from zip321.guard import receivers  # noqa: E402
from zip321.refund import fetch  # noqa: E402
from zip321.uri import Payment, build, format_amount  # noqa: E402

CUSTOMER = "docs/live/kitrecv.ufvk.txt"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wallet-url", default="http://127.0.0.1:18242/")
    ap.add_argument("--customer-url", default="http://127.0.0.1:18322/")
    ap.add_argument("--env-file")
    ap.add_argument("--amount-zat", type=int, default=30000)
    ap.add_argument("--log", required=True)
    ap.add_argument("--record", default=str(ROOT / "docs" / "live" / "refund-sapling-live.json"))
    a = ap.parse_args()
    provider = Zecd(a.wallet_url, a.env_file)
    customer = Zecd(a.customer_url, a.env_file)
    got = customer.call("z_getaddressforaccount", 0, ["sapling"])
    sap = [raw for kind, raw in receivers(got["address"]) if kind == "sapling"]
    if len(sap) != 1:
        raise SystemExit("the customer wallet gave no Sapling receiver")
    to = encode_sapling("test", sap[0])
    day = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    log(f"# zip321 refund-check live run (Sapling), Zcash testnet, {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    log(f"# provider: testnet zecd wallet (z_sendmany); customer: the zecd wallet of {CUSTOMER}")
    log(f"# customer's Sapling address from its wallet: z_getaddressforaccount 0 [\"sapling\"] -> {got['address'][:20]}... "
        f"(diversifier index {got.get('diversifier_index')}), its Sapling receiver as {to}")
    log("# lookups: python -m zip321 refund-check --txid (public lightwalletd testnet.zec.rocks, read-only)")
    log()
    memo = f"refund R-4 zip321-kit {day} sapling"
    uri = build(Payment(address=to, amount_zat=a.amount_zat, memo=memo.encode()), network="test")
    log(f"## R-4 (Sapling): request {format_amount(a.amount_zat)} ZEC to the customer's Sapling address, memo {memo!r}")
    log(f"#   request: {uri}")
    txid = provider.pay(to, a.amount_zat, memo.encode().hex(), log)
    log(f"  sent: txid {txid}")
    row = {"case": "sapling", "order": "R-4", "uri": uri, "paid_to": to, "paid_zat": a.amount_zat, "txid": txid}
    log("  checked at once, before it is mined:")
    row["at_once"] = check(uri, txid, customer=CUSTOMER)["verdict"]
    log()
    log("## waiting for 3 confirmations")
    for _ in range(80):
        _hex, h, tip = fetch(txid)
        if h and tip - h + 1 >= 3:
            break
        time.sleep(30)
    log(f"  tip {tip}, height {h}")
    log()
    log("## R-4 (Sapling) after confirmation")
    row["verdict"] = check(uri, txid, customer=CUSTOMER)["verdict"]
    log("  the same check with the provider's viewing key as well (its Sapling OVK opens what it paid):")
    row["verdict_with_provider_key"] = check(uri, txid, provider=True, customer=CUSTOMER)["verdict"]
    log("  the same transaction with the earlier customer's key (it owns no Sapling receiver of the request):")
    r = refund_live.subprocess.run([sys.executable, "-m", "zip321", "refund-check", "--request", uri, "--txid", txid,
                                    "--ufvk", "@" + refund_live.CUSTOMER], capture_output=True, text=True,
                                   encoding="utf-8", cwd=ROOT)
    for line in (r.stdout + r.stderr).splitlines():
        log("  " + line)
    log(f"  exit {r.returncode}")
    hexed, h, _tip = fetch(txid)
    row["height"], row["tx"] = h, hexed
    log(f"  explorer: https://testnet.cipherscan.app/tx/{txid}")
    Path(a.log).write_text("\n".join(LOG) + "\n", encoding="utf-8")
    Path(a.record).write_text(json.dumps({"what": "refund-check live run, Zcash testnet: a Sapling refund, raw transaction "
                                          "from lightwalletd", "customer_ufvk": CUSTOMER, "provider_ufvk": PROVIDER,
                                          "refunds": [row]}, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
