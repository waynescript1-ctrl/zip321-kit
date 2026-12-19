"""Run cryppit's ZIP 320 TEX vectors against zip321-kit's address and URI code.

    python tools/conformance/tex/run_tex.py            # table, exit 1 on any disagreement
    python tools/conformance/tex/run_tex.py --json     # one record per case
    python tools/conformance/tex/run_tex.py --js       # the web page's parser (web/zip321.js, needs Node)

`tex-vectors.json` is https://github.com/cryppit/zcash-tex-vectors `vectors.json`
(version 3, commit 5fc7244, MIT, `LICENSE` next to it), unmodified. Each case is
checked on its own `consumer_network`. Cases marked `optional` (the `texregtest`
convention, which ZIP 320 does not specify) are reported, not counted.
What is compared: valid or rejected; for valid cases every field the vector
gives (network, pubkey hash, the P2PKH form, the scriptPubKey, the TEX form,
the recipients of a payment request). Error categories are worded differently
by every implementation, so a rejection agrees with any invalid case, as the
vectors' README asks.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from zip321 import Zip321Error, parse  # noqa: E402
from zip321.address import decode_address, encode_tex, encode_transparent  # noqa: E402
from zip321.encoding import EncodingError, bech32_decode, base58check_decode  # noqa: E402

VECTORS = Path(__file__).with_name("tex-vectors.json")


def _ours(case: dict) -> dict:
    """What zip321-kit makes of one case: {"valid": False, "error": ...} or the fields a vector compares."""
    inp, net = case["input"], case["consumer_network"]
    try:
        if case["direction"] == "payment_request":
            req = parse(inp, network=net)
            return {"valid": True, "recipients": [
                {"index": i, "address": p.address, "tex": p.address.lower().startswith(("tex1", "textest1")),
                 "memo": p.memo is not None} for i, p in enumerate(req.payments)]}
        info = decode_address(inp)
        if case["direction"] == "decode":
            if info.kind != "tex":
                return {"valid": False, "error": f"not a TEX address ({info.kind})"}
            if info.network != net:
                return {"valid": False, "error": "wrong-network"}
            h = bech32_decode(inp)[1]
            return {"valid": True, "network": info.network, "pubkey_hash": h.hex(),
                    "transparent": encode_transparent("p2pkh", info.network, h),
                    "script_pubkey": "76a914" + h.hex() + "88ac"}
        # from_transparent
        if info.kind != "p2pkh":
            return {"valid": False, "error": "not-p2pkh" if info.kind == "p2sh" else f"not transparent ({info.kind})"}
        if info.network != net:
            return {"valid": False, "error": "wrong-network"}
        h = base58check_decode(inp)[2:]
        return {"valid": True, "network": info.network, "tex": encode_tex(info.network, h), "pubkey_hash": h.hex()}
    except (Zip321Error, EncodingError, ValueError, KeyError) as exc:
        return {"valid": False, "error": getattr(exc, "code", type(exc).__name__)}


def _agrees(case: dict, ours: dict) -> bool:
    exp = case["expect"]
    if not exp["valid"]:
        return not ours["valid"]
    if not ours["valid"]:
        return False
    return all(ours.get(k) == v for k, v in exp.items() if k != "valid")


def _js_results(node: str = "node") -> list[dict]:
    script = Path(__file__).with_name("tex_js.js")
    out = subprocess.run([node, str(script)], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return json.loads(out)


def run(js: bool = False) -> list[dict]:
    data = json.loads(VECTORS.read_text(encoding="utf-8"))
    theirs = _js_results() if js else None
    out = []
    for n, case in enumerate(data["cases"]):
        ours = theirs[n] if js else _ours(case)
        out.append({"id": case["id"], "direction": case["direction"], "consumer_network": case["consumer_network"],
                    "optional": bool(case.get("optional")), "expected_valid": case["expect"]["valid"],
                    "ours": ours, "agrees": _agrees(case, ours)})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--js", action="store_true", help="run web/zip321.js through Node instead of the Python parser")
    args = ap.parse_args(argv)
    rows = run(js=args.js)
    counted = [r for r in rows if not r["optional"]]
    bad = [r for r in counted if not r["agrees"]]
    if args.json:
        print(json.dumps({"vectors": "cryppit/zcash-tex-vectors v3 (5fc7244)", "parser": "zip321-kit web/zip321.js" if args.js else "zip321-kit (Python)",
                          "agree": len(counted) - len(bad), "counted": len(counted),
                          "optional": len(rows) - len(counted), "cases": rows}, indent=1))
    else:
        for r in rows:
            mark = "ok  " if r["agrees"] else ("opt " if r["optional"] else "FAIL")
            got = "valid" if r["ours"]["valid"] else "rejected: " + str(r["ours"]["error"])
            print(f"{mark} {r['id']:<32} {r['direction']:<16} {r['consumer_network']:<7} {got}")
        print(f"agree {len(counted) - len(bad)}/{len(counted)}, optional {len(rows) - len(counted)} not counted")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
