"""Conformance adapter for Z-Lens (https://github.com/peri-ml/z-lens), `zlens.zip321.parse_zip321_uri`.

Z-Lens must be installed in its own virtual environment; run the adapter with that
environment's Python in isolated mode, so nothing from this repository is imported:

    python -m zip321 conformance -- "<venv>/Scripts/python.exe" -I tools/conformance/zlens/zlens_adapter.py

Reads one URI on stdin and prints one JSON line (see zip321/conformance.py).
Z-Lens has no network parameter and no switch to turn address checks off, so
ZIP321_NETWORK and ZIP321_SKIP_ADDRESS_CHECK are ignored. Unknown optional
parameters are dropped by Z-Lens (with a warning), so `other_params` is not
printed and not compared; `req-asset` is not supported by Z-Lens, so `asset`
is not printed either.
"""

import json
import sys

from zlens.zip321 import parse_zip321_uri


def main() -> int:
    uri = sys.stdin.buffer.read().decode("utf-8").strip("\r\n")
    res = parse_zip321_uri(uri)
    if not res.is_valid:
        out = {"ok": False, "detail": res.errors}  # Z-Lens has messages, not error codes
    else:
        payments = []
        for r in res.recipients:
            memo = r.memo_validation
            payments.append({
                "index": r.index,
                "address": r.address,
                "amount_zat": None if r.amount_zatoshis is None else str(r.amount_zatoshis),
                "memo_hex": None if memo is None or memo.raw_bytes is None else memo.raw_bytes.hex(),
                "label": r.label,
                "message": r.message,
            })
        out = {"ok": True, "payments": payments, "warnings": res.warnings}
    sys.stdout.buffer.write((json.dumps(out, ensure_ascii=False) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
