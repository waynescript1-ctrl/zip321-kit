"""Differential fuzzing: our parser against another parser's conformance adapter.

    python tools/fuzz_differential.py -n 3000 -- <adapter command>

Mutates the vector URIs (seeded, reproducible), runs each through the adapter
(the same stdin/stdout protocol as `zip321 conformance`) and through the
built-in parser, and groups the disagreements: accept/reject splits by our
error code, and payment-field differences by field. Prints a summary and up to
three example URIs per group. Not run in CI (needs the other parser).
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zip321.cli import adapter_output  # noqa: E402
from zip321.conformance import COMPARED, load_vectors, run_command  # noqa: E402

ALPHABET = "0123456789abcxyzAZ.=&?%:+-_/#~ é"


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=321)
    ap.add_argument("--jobs", "-j", type=int, default=8)
    ap.add_argument("--json", help="write every disagreement to this file")
    ap.add_argument("command", nargs="+")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    rng = random.Random(args.seed)
    seeds = [v["uri"] for v in load_vectors()["vectors"] if "placeholder-address" not in v.get("tags", ())]
    uris = list(dict.fromkeys(mutate(rng, rng.choice(seeds)) for _ in range(args.n)))
    cmd = " ".join(args.command)

    def one(uri: str):
        return uri, adapter_output(uri), run_command(cmd, {"uri": uri})

    with ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(one, uris))

    groups: dict[str, list] = collections.defaultdict(list)
    crashes = 0
    both_ok = both_bad = 0
    for uri, ours, theirs in results:
        if theirs.get("ok") is None:
            crashes += 1
            groups["adapter crash: " + str(theirs.get("_crash"))[:60]].append((uri, ours, theirs))
        elif ours["ok"] and not theirs["ok"]:
            groups[f"we accept, they reject ({theirs.get('error')})"].append((uri, ours, theirs))
        elif not ours["ok"] and theirs["ok"]:
            groups[f"we reject ({ours['error']}), they accept"].append((uri, ours, theirs))
        elif ours["ok"]:
            both_ok += 1
            a, b = ours["payments"], theirs.get("payments") or []
            if len(a) != len(b):
                groups["payment count differs"].append((uri, ours, theirs))
                continue
            for pa, pb in zip(sorted(a, key=lambda p: p["index"]), sorted(b, key=lambda p: p.get("index", 0))):
                diff = [k for k in COMPARED if k in pb and pb[k] != pa.get(k, {} if k == "other_params" else None)]
                if diff:
                    groups["field differs: " + ",".join(diff)].append((uri, ours, theirs))
                    break
        else:
            both_bad += 1

    total = len(results)
    agree = total - sum(len(g) for g in groups.values())
    print(f"{cmd}\n{total} distinct mutated URIs (seed {args.seed}): both accept {both_ok}, both reject {both_bad}, "
          f"disagree {total - agree}, adapter crashes {crashes}\n")
    for name, items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        print(f"{len(items):5}  {name}")
        for uri, ours, theirs in items[:3]:
            print(f"         {uri}")
            if "field" in name:
                print(f"           ours:   {json.dumps(ours['payments'], ensure_ascii=False)[:200]}")
                print(f"           theirs: {json.dumps(theirs.get('payments'), ensure_ascii=False)[:200]}")
    if args.json:
        Path(args.json).write_text(json.dumps({k: v for k, v in groups.items()}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
