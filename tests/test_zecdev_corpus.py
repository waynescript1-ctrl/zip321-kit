"""The ZecDev corpus (tools/conformance/zecdev): conversion, our result, and the numbers in CONFORMANCE.md."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from zip321 import conformance

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "tools" / "conformance" / "zecdev"
VECTORS = HERE / "zecdev-vectors.json"
RESULTS = HERE / "results"
DOC = (ROOT / "docs" / "CONFORMANCE.md").read_text(encoding="utf-8")

spec = importlib.util.spec_from_file_location("zecdev_corpus", ROOT / "tools" / "zecdev_corpus.py")
zc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zc)

# The three vectors where our reading differs from the corpus (docs/CONFORMANCE.md).
EXPECTED_FAILS = {
    "structure_empty_request",
    "structure_empty_request_query_marker",
    "spec_invalid_zero_valued_transparent_output",
}


def test_corpus_file_and_license():
    data = conformance.load_vectors(VECTORS)
    assert data["count"] == len(data["vectors"]) == 51
    assert len({v["id"] for v in data["vectors"]}) == 51
    assert data["source_commit"].startswith("f76de74")
    assert "ZecDev" in (HERE / "LICENSE").read_text(encoding="utf-8")


def test_convert_vector_maps_fields():
    v = {
        "name": "x", "description": "d", "uri": "zcash:a?memo=SGk", "network": "test",
        "payments": [{"index": 0, "address": "a", "amountZat": None, "memoBase64": "SGk",
                      "label": "", "message": None, "other": [["future-param", "hello world"]]}],
        "oracleSkip": True, "oracleSkipReason": "r",
    }
    out = zc.convert_vector(v, True, "valid/structure.json")
    assert out["uri"] == v["uri"] and out["network"] == "test" and "oracle-skip" in out["tags"]
    p = out["payments"][0]
    assert p["memo_hex"] == b"Hi".hex() and p["amount_zat"] is None and p["label"] == ""
    assert p["other_params"] == {"future-param": "hello world"}
    assert zc._memo_hex("") == ""
    bad = zc.convert_vector({"name": "y", "description": "d", "uri": "", "network": "test", "error": "parseError"},
                            False, "invalid/structure.json")
    assert bad["error"] == "parseError" and "payments" not in bad


def test_builtin_parser_differs_only_where_documented():
    vectors = conformance.load_vectors(VECTORS)["vectors"]
    report = conformance.run(None, vectors)
    assert {o.vector["id"] for o in report.failed} == EXPECTED_FAILS
    recorded = json.loads((RESULTS / "zip321-kit-python.json").read_text(encoding="utf-8"))
    assert {f["id"] for f in recorded["failures"]} == EXPECTED_FAILS


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_js_parser_same_result():
    out = subprocess.run(
        [sys.executable, "-m", "zip321", "conformance", "--vectors", str(VECTORS), "--json", "--",
         "node", "adapters/node_adapter.js"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    )
    data = json.loads(out.stdout)
    assert {f["id"] for f in data["failures"]} == EXPECTED_FAILS


def test_numbers_in_conformance_md_match_recorded_runs():
    for f in RESULTS.glob("*.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        passed, total = data["passed"], data["total"]
        row = next(line for line in DOC.splitlines() if f"zecdev/results/{f.name})" in line)
        assert f"| {passed}/{total} |" in row, (f.name, row)
