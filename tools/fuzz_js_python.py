"""Differential fuzzing of the two implementations in this repository: Python and web/zip321.js.

    python tools/fuzz_js_python.py                 # 10 000 links, seed 321
    python tools/fuzz_js_python.py -n 1000 --seed 7 --json report.json

Builds N mutated links (seeded, reproducible), sends them to Node.js in one
batch and checks that both sides

* never crash (anything but a Zip321Error is a crash),
* give the same verdict, error code and offending parameter,
* return the same payments for an accepted link,
* give the same text safety warnings, --shielded-only and --require-orchard
  issues for an accepted link.

Mutations: 1-3 random character edits of the conformance vector URIs (as in
tests/test_fuzz.py), plus edits that put percent-encoded text into a label,
message or memo: bidi controls, zero-width characters, look-alike Cyrillic
letters, a byte order mark, an address. Exit 1 on any crash or disagreement.
It takes about 2 s, so tests/test_fuzz.py runs all 10 000 links on every test run
(ZIP321_FUZZ_LINKS sets another count).
"""

from __future__ import annotations

import argparse
import base64
import collections
import json
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from zip321 import Zip321Error, parse, require_orchard_issues, shielded_only_issues, text_safety_issues  # noqa: E402
from zip321.conformance import load_vectors  # noqa: E402

ALPHABET = "0123456789abcxyzAZ.=&?%:+-_/#~ é"
# percent-encoded pieces a label, message or memo can carry
TEXT_PIECES = [
    "Shop", "%20", "Z%D1%81ash", "%D0%B0", "%CE%A9", "%E2%80%AE", "%E2%81%A6", "%E2%80%8B", "%E2%80%8D", "%EF%BB%BF",
    "%00", "%0A", "%F0%9F%91%A8", "%C2%AD", "zcash%3A", "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC",
    "ZTESTSAPLING10YY2EX5DCQKCLHC7Z7YRNJQ2Z6FEYJAD56PTWLFGMY77DMAQQRL9GYHPRDX59QGMSNYFSKA2KEZ", "%E2%84%AA", "%FF",
]
MEMO_TEXTS = ["Order 42", "Z\u0441ash", "pay t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC", "a\u202eb", "\ufeffhi", "x\u200by", "ok"]

JS = r"""
const Z = require('./web/zip321.js');
const us = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const clean = (x) => JSON.parse(JSON.stringify(x));
process.stdout.write(JSON.stringify(us.map(u => {
  let req;
  try { req = Z.parse(u); }
  catch (e) { if (!(e instanceof Z.Zip321Error)) return { crash: String(e && e.stack || e) }; return { ok: false, error: e.code, param: e.param }; }
  try {
    const out = Z.toJSON(req);
    out.text = Z.textSafetyIssues(req);
    out.shielded = Z.shieldedOnlyIssues(req).map(i => [i.payment, i.code]);
    out.orchard = Z.requireOrchardIssues(req).map(i => [i.payment, i.code, i.transparent]);
    return clean(out);
  } catch (e) { return { crash: String(e && e.stack || e) }; }
})));
"""


def mutate(rng: random.Random, uri: str) -> str:
    for _ in range(rng.randint(1, 3)):
        i = rng.randrange(len(uri) + 1)
        op = rng.randrange(3)
        if op == 0:
            uri = uri[:i] + rng.choice(ALPHABET) + uri[i:]
        elif op == 1 and uri:
            uri = uri[: max(i - 1, 0)] + uri[i:]
        else:
            uri = uri[:i] + rng.choice(ALPHABET) + uri[i + 1 :]
    return uri


def mutate_text(rng: random.Random, uri: str) -> str:
    """Add or extend a label, message or memo with percent-encoded text."""
    sep = "&" if "?" in uri else "?"
    field = rng.choice(["label", "message", "memo", "label.1", "message.1"])
    if field.startswith("memo"):
        value = base64.urlsafe_b64encode(rng.choice(MEMO_TEXTS).encode()).decode().rstrip("=")
    else:
        value = "".join(rng.choice(TEXT_PIECES) for _ in range(rng.randint(1, 4)))
    uri = f"{uri}{sep}{field}={value}"
    return mutate(rng, uri) if rng.random() < 0.2 else uri


def make_links(n: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    vectors = [v for v in load_vectors()["vectors"] if "placeholder-address" not in v.get("tags", ())]
    seeds = [v["uri"] for v in vectors]
    valid = [v["uri"] for v in vectors if v["valid"]]
    return [mutate_text(rng, rng.choice(valid)) if rng.random() < 0.35 else mutate(rng, rng.choice(seeds)) for _ in range(n)]


def python_side(uri: str) -> dict:
    try:
        req = parse(uri)
    except Zip321Error as exc:
        return {"ok": False, "error": exc.code, "param": exc.param}
    except Exception as exc:  # noqa: BLE001 - any other exception is the finding
        return {"crash": repr(exc)}
    out = req.to_json()
    for p in out["payments"]:
        p.pop("address_info", None)
    out["text"] = [i.to_json() for i in text_safety_issues(req)]
    out["shielded"] = [[i.payment, i.code] for i in shielded_only_issues(req)]
    out["orchard"] = [[i.payment, i.code, list(i.transparent)] for i in require_orchard_issues(req)]
    return out


def run(n: int = 10_000, seed: int = 321, node: str | None = None) -> dict:
    node = node or shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js not found")
    links = make_links(n, seed)
    t0 = time.perf_counter()
    py = [python_side(u) for u in links]
    t1 = time.perf_counter()
    r = subprocess.run([node, "-e", JS], input=json.dumps(links).encode(), capture_output=True, cwd=ROOT, timeout=600)
    t2 = time.perf_counter()
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode())
    js = json.loads(r.stdout)
    crashes, disagree = [], []
    codes: collections.Counter = collections.Counter()
    warned: collections.Counter = collections.Counter()
    accepted = 0
    for uri, a, b in zip(links, py, js):
        if "crash" in a or "crash" in b:
            crashes.append({"uri": uri, "python": a, "js": b})
            continue
        if a != b:
            disagree.append({"uri": uri, "python": a, "js": b})
            continue
        if a["ok"]:
            accepted += 1
            for w in a["text"]:
                warned[w["code"]] += 1
        else:
            codes[a["error"]] += 1
    return {
        "seed": seed,
        "links": n,
        "distinct": len(set(links)),
        "accepted": accepted,
        "rejected": sum(codes.values()),
        "with_text_warnings": sum(1 for a in py if a.get("ok") and a["text"]),
        "text_warnings": dict(sorted(warned.items())),
        "shielded_only_flagged": sum(1 for a in py if a.get("ok") and a["shielded"]),
        "require_orchard_flagged": sum(1 for a in py if a.get("ok") and a["orchard"]),
        "error_codes": dict(codes.most_common()),
        "crashes": crashes,
        "disagreements": disagree,
        "seconds": {"python": round(t1 - t0, 2), "node": round(t2 - t1, 2)},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-n", type=int, default=10_000)
    ap.add_argument("--seed", type=int, default=321)
    ap.add_argument("--json", help="write the full report to this file")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    rep = run(args.n, args.seed)
    print(f"seed {rep['seed']}: {rep['links']} links ({rep['distinct']} distinct), accepted {rep['accepted']}, "
          f"rejected {rep['rejected']}, crashes {len(rep['crashes'])}, disagreements {len(rep['disagreements'])}")
    print(f"accepted links with text warnings: {rep['with_text_warnings']} {rep['text_warnings']}")
    print(f"--shielded-only flags {rep['shielded_only_flagged']}, --require-orchard flags {rep['require_orchard_flagged']}")
    print(f"error codes: {rep['error_codes']}")
    print(f"time: Python {rep['seconds']['python']} s, Node {rep['seconds']['node']} s")
    for item in (rep["crashes"] + rep["disagreements"])[:5]:
        print(json.dumps(item, ensure_ascii=False)[:600])
    if args.json:
        Path(args.json).write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 1 if rep["crashes"] or rep["disagreements"] else 0


if __name__ == "__main__":
    sys.exit(main())
