"""Live run of `zip321 txcheck` on testnet: build, check, and only then broadcast.

The transaction is built by zcash-devtool (PCZT: create -> prove -> sign -> extract) in WSL, from a
testnet wallet that holds a seed (`wallet init`). The raw transaction is written to a file and
NOT sent. `python -m zip321 txcheck` reads it with the wallet's UFVK. Only on MATCH (exit 0) are
those exact bytes broadcast, with `sendrawtransaction` on a zecd node. A transaction built for
another recipient than the request is checked the same way and never sent.

Two local additions to zcash-devtool (commit 8bb1378, tools/zcash-devtool-txcheck.patch): `pczt extract`
writes the raw transaction to $PCZT_EXTRACT_HEX (upstream it only prints the txid), and `pczt sign`
also signs Ironwood spends (upstream it collects Orchard, Sapling and transparent spends only).

    ZECD_RPC_PASSWORD=... python tools/txcheck_live.py --ufvk @wallet.ufvk.txt --spent-zat 1200000 \\
        --uri "zcash:utest1...?amount=0.001&memo=..." --wrong-to utest1... --log docs/runs/txcheck-2026-12-20.txt

Secrets: the seed stays in the devtool wallet (age-encrypted); the RPC password is read from the
environment and never printed.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zip321.uri import parse  # noqa: E402

LOG: list[str] = []


def log(line: str = "") -> None:
    print(line, flush=True)
    LOG.append(line)


def wsl(distro: str, script: str, timeout: int = 900) -> tuple[int, str]:
    r = subprocess.run(["wsl", "-d", distro, "--", "bash", "-c", script], capture_output=True, timeout=timeout)
    out = (r.stdout + r.stderr).decode("utf-8", "replace")
    return r.returncode, "\n".join(x for x in out.splitlines() if " INFO " not in x and "\x1b[" not in x)


def build(a, to: str, value: int, memo: bytes | None, name: str) -> tuple[str, str]:
    """PCZT create -> prove -> sign -> extract (no broadcast). Returns (txid, raw hex)."""
    d, w, ident, work = a.devtool, a.wallet, a.identity, a.workdir
    memo_arg = f"--memo '{memo.decode()}'" if memo else ""
    steps = [
        f"{d} pczt -w {w} create --address {to} --value {value} {memo_arg} --output {work}/{name}.pczt",
        f"{d} pczt -w {w} prove -i {ident} {work}/{name}.pczt --output {work}/{name}.proved",
        f"{d} pczt -w {w} sign -i {ident} {work}/{name}.proved --output {work}/{name}.signed",
        f"PCZT_EXTRACT_HEX={work}/{name}.hex {d} pczt -w {w} extract < {work}/{name}.signed",
    ]
    out = ""
    for s in steps:
        log(f"$ {s.replace(d, 'zcash-devtool')}")
        rc, out = wsl(a.distro, f"mkdir -p {work} && {s}")
        if rc:
            log(out[-1500:])
            raise SystemExit(f"step failed: rc={rc}")
    txid = out.strip().splitlines()[-1].strip()
    rc, hexed = wsl(a.distro, f"cat {work}/{name}.hex")
    log(f"  built, NOT broadcast: txid {txid}, {len(hexed.strip()) // 2} bytes")
    return txid, hexed.strip()


def txcheck(a, tx_hex: str, uri: str) -> tuple[int, str]:
    f = ROOT / ".txcheck-live.hex"
    f.write_text(tx_hex, encoding="ascii")
    try:
        cmd = [sys.executable, "-m", "zip321", "txcheck", "--tx", f"@{f}", "--uri", uri, "--ufvk", a.ufvk]
        if a.spent_zat is not None:
            cmd += ["--spent-zat", str(a.spent_zat)]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    finally:
        f.unlink(missing_ok=True)
    shown = " ".join(x if not x.startswith("@") else "@wallet.ufvk.txt" for x in cmd[2:]).replace(str(f), "tx.hex")
    log(f"$ python {shown[:200]}{'...' if len(shown) > 200 else ''}")
    for line in r.stdout.splitlines():
        log("  " + line)
    log(f"  exit {r.returncode}")
    return r.returncode, r.stdout


def broadcast(a, tx_hex: str) -> str:
    pw = os.environ.get("ZECD_RPC_PASSWORD")
    if not pw:
        raise SystemExit("ZECD_RPC_PASSWORD is not set")
    body = json.dumps({"jsonrpc": "1.0", "id": 1, "method": "sendrawtransaction", "params": [tx_hex]}).encode()
    auth = base64.b64encode(f"{a.rpc_user}:{pw}".encode()).decode()
    req = urllib.request.Request(a.rpc, data=body, headers={"Content-Type": "application/json", "Authorization": "Basic " + auth})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            res = json.loads(r.read())
    except urllib.error.HTTPError as e:
        res = json.loads(e.read() or b"{}")
    log(f"$ sendrawtransaction <the checked hex>  (zecd {a.rpc})")
    log(f"  {json.dumps(res)[:300]}")
    if res.get("error"):
        raise SystemExit("broadcast failed")
    return res["result"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--uri", required=True)
    ap.add_argument("--ufvk", required=True, help="@file with the payer wallet's UFVK")
    ap.add_argument("--spent-zat", type=int)
    ap.add_argument("--wrong-to", required=True, help="a recipient that is NOT the request's: this build must be refused")
    ap.add_argument("--log", required=True)
    ap.add_argument("--distro", default="Ubuntu")
    ap.add_argument("--devtool", default="~/zcash-devtool/target/release/zcash-devtool")
    ap.add_argument("--wallet", default="~/txcheck/wallet")
    ap.add_argument("--identity", default="~/txcheck/age.txt")
    ap.add_argument("--workdir", default="~/txcheck/run")
    ap.add_argument("--rpc", default="http://127.0.0.1:18242/")
    ap.add_argument("--rpc-user", default="zec")
    a = ap.parse_args()

    req = parse(a.uri, network="test")
    p = req.payments[0]
    log(f"# zip321 txcheck live run, Zcash testnet, {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    log("# builder: zcash-devtool (PCZT), checker: python -m zip321 txcheck, broadcast: zecd sendrawtransaction")
    log(f"# request: {a.uri}")
    log(f"#   payment 1: {p.amount_zec} ZEC to {p.address[:20]}...{p.address[-8:]}, memo {p.memo!r}")
    log()

    log("## 1. A transaction built for a different recipient: refused, never sent")
    bad_txid, bad_hex = build(a, a.wrong_to, p.amount_zat, p.memo, "wrong")
    rc, _ = txcheck(a, bad_hex, a.uri)
    if rc == 0:
        raise SystemExit("the wrong transaction matched: stop")
    log(f"  -> MISMATCH: not broadcast. {bad_txid} never reaches the network.")
    log()

    log("## 2. The transaction for the request: checked, then broadcast byte for byte")
    txid, tx_hex = build(a, p.address, p.amount_zat, p.memo, "good")
    rc, _ = txcheck(a, tx_hex, a.uri)
    if rc != 0:
        raise SystemExit("the transaction did not match: not broadcast")
    sent = broadcast(a, tx_hex)
    log(f"  -> MATCH, broadcast: txid {sent}")
    log(f"  explorer: https://testnet.cipherscan.app/tx/{sent}")
    Path(a.log).write_text("\n".join(LOG) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
