"""Convert the ZecDev shared ZIP 321 corpus into this kit's vector format.

    python tools/zecdev_corpus.py --corpus <zcash-zip321-test-vectors checkout>
    python -m zip321 conformance --vectors tools/conformance/zecdev/zecdev-vectors.json
    python -m zip321 conformance --vectors tools/conformance/zecdev/zecdev-vectors.json -- node adapters/node_adapter.js

The corpus (https://github.com/zecdev/zcash-zip321-test-vectors, MIT) is the set
of vectors written for the Swift and Kotlin ZIP 321 libraries and checked against
the librustzcash `zip321` crate. This kit did not write it, so running it is an
outside check of our parser, and any adapter can run it the same way.

Field mapping: `memoBase64` is decoded to `memo_hex`, `amountZat` becomes the
decimal string `amount_zat` (null stays null), `other` pairs become
`other_params`; the corpus's `error` discriminant is kept as the expected code
(our codes are named differently, so codes are reported, not required). The
corpus's `name` becomes `id`; its `description` becomes `why`; `oracleSkip`
vectors get the tag `oracle-skip`. Nothing else is changed: every URI is copied
byte for byte, and `--check` fails if the committed file differs from a fresh
conversion.
"""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tools" / "conformance" / "zecdev" / "zecdev-vectors.json"
SOURCE = "https://github.com/zecdev/zcash-zip321-test-vectors"


def _memo_hex(b64: str | None) -> str | None:
    if b64 is None:
        return None
    return base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).hex()


def convert_vector(v: dict, valid: bool, file: str) -> dict:
    out: dict = {"id": v["name"], "uri": v["uri"], "valid": valid}
    tags = [file.split("/")[0], Path(file).stem]
    if v.get("oracleSkip"):
        tags.append("oracle-skip")
    out["tags"] = tags
    if v.get("network"):
        out["network"] = v["network"]
    if valid:
        out["payments"] = [
            {
                "index": p["index"],
                "address": p["address"],
                "amount_zat": None if p["amountZat"] is None else str(p["amountZat"]),
                "memo_hex": _memo_hex(p["memoBase64"]),
                "label": p["label"],
                "message": p["message"],
                "other_params": {k: val for k, val in p.get("other") or []},
            }
            for p in v["payments"]
        ]
    else:
        out["error"] = v["error"]
    out["why"] = v["description"] + (f" [oracleSkip: {v['oracleSkipReason']}]" if v.get("oracleSkip") else "")
    return out


def convert(corpus: Path) -> dict:
    vectors = []
    for kind in ("valid", "invalid"):
        for f in sorted((corpus / "vectors" / kind).glob("*.json")):
            rel = f"{kind}/{f.name}"
            for v in json.loads(f.read_text(encoding="utf-8")):
                vectors.append(convert_vector(v, kind == "valid", rel))
    commit = None
    try:
        commit = subprocess.run(
            ["git", "-C", str(corpus), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    return {
        "name": "ZecDev zcash-zip321-test-vectors, converted by tools/zecdev_corpus.py",
        "source": SOURCE,
        "source_commit": commit,
        "license": "MIT, Copyright (c) 2026 ZecDev (see LICENSE in this folder)",
        "format": 1,
        "tags": {"oracle-skip": "The corpus marks the Rust oracle as unable to judge this vector."},
        "count": len(vectors),
        "vectors": vectors,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", required=True, help="checkout of zcash-zip321-test-vectors")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--check", action="store_true", help="fail if --out differs from a fresh conversion")
    args = ap.parse_args()
    text = json.dumps(convert(Path(args.corpus)), indent=1, ensure_ascii=False) + "\n"
    out = Path(args.out)
    if args.check:
        same = out.is_file() and out.read_text(encoding="utf-8") == text
        print("up to date" if same else f"{out} differs from the corpus")
        return 0 if same else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {out} ({text.count(chr(10))} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
