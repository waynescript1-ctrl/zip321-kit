"""adapters/naive_adapter.mjs: the adapter template runs, and the README row for it is its real score."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
ADAPTER = ["node", "adapters/naive_adapter.mjs"]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")


def test_naive_parser_reads_1_pct_30_as_10_zec():
    out = subprocess.run(ADAPTER, cwd=ROOT, input=b"zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30",
                         capture_output=True, check=True)
    assert json.loads(out.stdout)["payments"][0]["amount_zat"] == "1000000000"


def test_readme_row_is_the_real_score():
    out = subprocess.run([sys.executable, "-m", "zip321", "conformance", "--json", "--", *ADAPTER],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    data = json.loads(out.stdout)
    failed = {f["id"] for f in data["failures"]}
    assert "zip-invalid-pct-in-amount" in failed
    row = next(line for line in README.splitlines() if "naive_adapter.mjs)" in line and line.startswith("|"))
    assert re.search(rf"\| {data['passed']}/{data['total']} \|", row), row
