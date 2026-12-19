"""Run the ZIP 321 vectors through zcash-devtool's `inspect` and compare.

zcash-devtool (https://github.com/zcash/zcash-devtool) is the Zcash developer
CLI built on librustzcash. `zcash-devtool inspect <data>` tries
`zip321::TransactionRequest::from_uri` first and prints the parsed request on
stderr; anything it cannot read ends in "does not match known Zcash data
formats" with exit code 2. This script turns that text into the zip321-kit
adapter protocol (see zip321/conformance.py) and runs every vector.

    python tools/devtool_compare.py                       # find the binary, run all vectors
    python tools/devtool_compare.py --devtool PATH        # a given binary
    python tools/devtool_compare.py --devtool "wsl -e ~/zcash-devtool/target/release/zcash-devtool"
    python tools/devtool_compare.py --json results.json   # also write every outcome

Without a binary it prints how to build one and exits 0, so CI without Rust
skips cleanly. The binary is looked up in this order: --devtool, the
ZCASH_DEVTOOL environment variable, `zcash-devtool` on PATH, and on Windows
`~/zcash-devtool/target/release/zcash-devtool` inside WSL.

Internal: `--adapter` reads one URI on stdin and prints one JSON line; the
conformance runner calls the script that way once per vector.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

WSL_BINARY = "~/zcash-devtool/target/release/zcash-devtool"
NOT_RECOGNISED = "does not match known Zcash data formats"

_PAYMENT = re.compile(r"^ Payment #(\d+):\s*$")
_FIELD = re.compile(r"^   - (Address|Amount|Memo|Label|Message|[^:\s][^:]*): ?(.*)$")
_ZATS = re.compile(r"^(\d+) zatoshis\b")


# --------------------------------------------------------------------------- parsing


def memo_hex(rendered: str) -> str | None:
    """Turn devtool's memo rendering back into hex (trailing zero bytes dropped).

    devtool (zcash_protocol 0.12 `Memo` Debug) prints `empty`, `'text'`,
    `Memo::Arbitrary(aa:bb:..)` (the 511 bytes after 0xFF),
    `Memo::Future(f7)` (only the first byte) or `invalid memo: ...`.
    Returns None when the bytes cannot be recovered from the text: a
    "future" memo (devtool prints only its first byte) or invalid UTF-8.
    """
    if rendered == "empty":
        return "f6"
    if len(rendered) >= 2 and rendered[0] == "'" and rendered[-1] == "'":
        return rendered[1:-1].encode("utf-8").hex()
    m = re.fullmatch(r"Memo::Arbitrary\(([0-9a-fA-F:]*)\)", rendered)
    if m:
        return (b"\xff" + bytes.fromhex(m.group(1).replace(":", ""))).rstrip(b"\0").hex()
    return None


def memo_first_byte(rendered: str) -> str | None:
    """The first memo byte, also for the lossy `Memo::Future(xx)` rendering."""
    m = re.fullmatch(r"Memo::Future\(([0-9a-fA-F]{1,2})\)", rendered)
    if m:
        return m.group(1).lower().zfill(2)
    h = memo_hex(rendered)
    return h[:2] if h else None


def parse_inspect(stderr: str, returncode: int) -> dict:
    """Map `zcash-devtool inspect <uri>` output to one adapter-protocol object."""
    text = stderr.replace("\r\n", "\n")
    if not text.lstrip().startswith("ZIP 321 payment request"):
        if NOT_RECOGNISED in text or returncode != 0:
            return {"ok": False, "error": "NOT_ZIP321", "detail": text.strip()[-300:]}
        # devtool recognised something else (an address, a hex blob, a key...)
        first = text.strip().splitlines()[0] if text.strip() else ""
        return {"ok": False, "error": "OTHER_FORMAT", "detail": first[:200]}

    payments: list[dict] = []
    raw: list[tuple[str, str]] = []
    current: dict | None = None
    last_key: str | None = None

    def close() -> None:
        if current is not None:
            current["_raw"] = raw.copy()
            payments.append(current)

    for line in text.split("\n"):
        pm = _PAYMENT.match(line)
        if pm:
            close()
            raw.clear()
            current = {"index": int(pm.group(1))}
            last_key = None
            continue
        if current is None:
            continue
        fm = _FIELD.match(line)
        if fm:
            raw.append((fm.group(1), fm.group(2)))
            last_key = fm.group(1)
        elif last_key is not None and line != "":
            # a value that contained a newline continues on the next line
            k, v = raw[-1]
            raw[-1] = (k, v + "\n" + line)
        elif last_key is not None and line == "":
            k, v = raw[-1]
            raw[-1] = (k, v + "\n")
    close()

    out_payments = []
    for p in payments:
        fields = dict(p.pop("_raw"))
        # an empty line separates payments, so strip the newline the loop kept
        fields = {k: v.rstrip("\n") for k, v in fields.items()}
        p["address"] = fields.get("Address")
        amount = fields.get("Amount", "")
        m = _ZATS.match(amount)
        p["amount_zat"] = m.group(1) if m else None
        if "Memo" in fields:
            h = memo_hex(fields["Memo"])
            if h is not None:
                p["memo_hex"] = h
            else:
                # not compared by the runner (unknown key); kept for the record
                p["memo_first_byte"] = memo_first_byte(fields["Memo"])
        else:
            p["memo_hex"] = None
        p["label"] = fields.get("Label")
        p["message"] = fields.get("Message")
        out_payments.append(p)
    return {"ok": True, "payments": out_payments}


# --------------------------------------------------------------------------- running


def find_devtool(explicit: str | None) -> list[str] | None:
    """Return the command (argv prefix) that runs zcash-devtool, or None."""
    if explicit:
        return shlex.split(explicit, posix=os.name != "nt") if " " in explicit else [explicit]
    env = os.environ.get("ZCASH_DEVTOOL")
    if env:
        return shlex.split(env, posix=os.name != "nt") if " " in env else [env]
    found = shutil.which("zcash-devtool")
    if found:
        return [found]
    if os.name == "nt" and shutil.which("wsl"):
        try:
            probe = subprocess.run(
                ["wsl", "-e", "sh", "-c", f"test -x {WSL_BINARY} && echo yes"],
                capture_output=True, timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if probe.stdout.strip() == b"yes":
            return ["wsl", "-e", WSL_BINARY]
    return None


def run_inspect(devtool: list[str], uri: str, timeout: float = 60.0) -> tuple[str, int]:
    """Run `inspect` on one URI. The URI goes in via stdin of a tiny shell so that
    `&`, `%`, quotes and spaces reach devtool byte for byte, also through wsl.exe."""
    if devtool[:2] == ["wsl", "-e"]:
        binary = devtool[2]
        cmd = ["wsl", "-e", "sh", "-c", f'u=$(cat); exec {binary} inspect "$u"']
        proc = subprocess.run(cmd, input=uri.encode("utf-8"), capture_output=True, timeout=timeout)
    else:
        proc = subprocess.run(devtool + ["inspect", uri], capture_output=True, timeout=timeout)
    return proc.stderr.decode("utf-8", "replace"), proc.returncode


def adapter_main(devtool: list[str]) -> int:
    uri = sys.stdin.buffer.read().decode("utf-8", "replace").rstrip("\r\n")
    stderr, code = run_inspect(devtool, uri)
    print(json.dumps(parse_inspect(stderr, code), ensure_ascii=False))
    return 0


def devtool_commit(devtool: list[str]) -> str:
    """Best effort: the git commit of the checkout the binary was built from."""
    if devtool[:2] == ["wsl", "-e"]:
        repo = devtool[2].rsplit("/target/", 1)[0]
        cmd = ["wsl", "-e", "sh", "-c", f"cd {repo} && git rev-parse HEAD"]
    else:
        repo = str(Path(devtool[-1]).resolve()).rsplit(os.sep + "target" + os.sep, 1)[0]
        cmd = ["git", "-C", repo, "rev-parse", "HEAD"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    rev = out.stdout.decode().strip()
    return rev if re.fullmatch(r"[0-9a-f]{40}", rev) else "unknown"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--devtool", help="path or command of zcash-devtool")
    ap.add_argument("--adapter", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--json", help="write every outcome to this file")
    ap.add_argument("--vectors", help="vector file (default: the bundled 147 vectors)")
    ap.add_argument("--jobs", "-j", type=int, default=8)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    devtool = find_devtool(args.devtool)
    if devtool is None:
        print("zcash-devtool not found; skipping. Build it with:\n"
              "  git clone https://github.com/zcash/zcash-devtool && cd zcash-devtool && cargo build --release\n"
              "then pass --devtool PATH or set ZCASH_DEVTOOL.")
        return 0
    if args.adapter:
        return adapter_main(devtool)

    from zip321 import conformance

    vectors = conformance.load_vectors(args.vectors)["vectors"]
    me = [sys.executable, str(Path(__file__).resolve()), "--adapter", "--devtool", " ".join(devtool)]
    cmd = subprocess.list2cmdline(me) if os.name == "nt" else shlex.join(me)
    report = conformance.run(cmd, vectors, jobs=args.jobs, timeout=120.0)
    commit = devtool_commit(devtool)

    print(f"zcash-devtool {commit}: {report.passed}/{len(report.outcomes)} vectors agree with " + ("zip321-kit" if args.vectors is None else Path(args.vectors).name))
    for o in report.failed:
        print(f"  {o.vector['id']}: {o.reason}")
    for o in report.outcomes:
        for p in (o.output or {}).get("payments") or []:
            if "memo_first_byte" in p:
                want = next((w.get("memo_hex") or "" for w in o.vector.get("payments", [])
                             if w["index"] == p.get("index")), "")
                same = "same" if want[:2] == p["memo_first_byte"] else f"DIFFERS from {want[:2]!r}"
                print(f"  {o.vector['id']}: memo shown only as first byte {p['memo_first_byte']!r} ({same})")
    if args.json:
        data = {
            "parser": f"zcash-devtool inspect @{commit[:7]}",
            "devtool_commit": commit,
            "passed": report.passed,
            "total": len(report.outcomes),
            "outcomes": [
                {
                    "id": o.vector["id"],
                    "valid": o.vector["valid"],
                    "tags": o.vector.get("tags", []),
                    "passed": o.passed,
                    "reason": o.reason,
                    "output": o.output,
                }
                for o in report.outcomes
            ],
        }
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
