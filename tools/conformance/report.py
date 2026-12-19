"""Run the vectors against several parsers and write the tables of docs/CONFORMANCE.md.

    python tools/conformance/report.py --out tools/conformance/results \
        --parser "zip321-kit (Python)=" \
        --parser "zip321 crate 0.11.0 (Rust)=path/to/zip321-conformance-adapter" \
        --parser "zcash-zip321 0.1.1 (npm)=node tools/conformance/js/zcash_zip321_adapter.mjs"

An empty command means the built-in Python parser. All vectors run, placeholder
ones included (adapters get ZIP321_SKIP_ADDRESS_CHECK=1 for those). Writes one
JSON file per parser with every outcome and prints Markdown to stdout.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from zip321 import conformance  # noqa: E402

GROUPS = (
    "zip-321-example", "unstoppable-pr", "syntax", "text", "amount", "memo", "multi",
    "address", "unified", "asset", "abnf-case", "network-context", "zip316-rev2",
)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--parser", action="append", required=True, help="NAME=COMMAND (empty command: built-in)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", "-j", type=int, default=8)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    vectors = conformance.load_vectors()["vectors"]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    reports = {}
    for spec in args.parser:
        name, _, cmd = spec.partition("=")
        report = conformance.run(cmd or None, vectors, jobs=args.jobs)
        reports[name] = report
        data = {
            "parser": name,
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
        (out_dir / f"{slug(name)}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")

    names = list(reports)
    print("| vector group | n | " + " | ".join(names) + " |")
    print("|---|---:|" + "---:|" * len(names))
    for g in ("all", *GROUPS):
        idx = [i for i, v in enumerate(vectors) if g == "all" or g in v.get("tags", ())]
        cells = []
        for n in names:
            ok = sum(reports[n].outcomes[i].passed for i in idx)
            cells.append(f"{ok}/{len(idx)}" if ok < len(idx) else f"**{ok}/{len(idx)}**")
        print(f"| {g} | {len(idx)} | " + " | ".join(cells) + " |")
    for kind, valid in (("valid vectors accepted", True), ("invalid vectors rejected", False)):
        idx = [i for i, v in enumerate(vectors) if v["valid"] is valid]
        cells = [f"{sum(reports[n].outcomes[i].passed for i in idx)}/{len(idx)}" for n in names]
        print(f"| *{kind}* | {len(idx)} | " + " | ".join(cells) + " |")
    for n in names:
        print(f"\n#### {n}: {reports[n].passed}/{len(vectors)}\n")
        for o in reports[n].failed:
            print(f"- `{o.vector['id']}`: {o.reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
