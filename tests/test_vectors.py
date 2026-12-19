"""Every conformance vector against the Python parser, plus runner self-tests."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from zip321 import CODES, conformance
from zip321.cli import adapter_output

ROOT = Path(__file__).resolve().parents[1]
DOC = conformance.load_vectors()
VECTORS = DOC["vectors"]


def test_bundled_file_is_regenerated(tmp_path):
    """tools/make_vectors.py output must equal the committed file."""
    before = (ROOT / "zip321" / "vectors" / "zip321-vectors.json").read_bytes()
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_vectors.py")], check=True, capture_output=True)
    assert (ROOT / "zip321" / "vectors" / "zip321-vectors.json").read_bytes() == before


def test_vector_file_shape():
    assert DOC["count"] == len(VECTORS) >= 140
    ids = [v["id"] for v in VECTORS]
    assert len(ids) == len(set(ids))
    for v in VECTORS:
        assert v["uri"] and v["why"]
        if v["valid"]:
            assert v["payments"]
        else:
            assert v["error"] in CODES
    tags = {t for v in VECTORS for t in v["tags"]}
    assert {"zip-321-example", "unstoppable-pr", "memo", "amount", "multi", "unified", "asset"} <= tags


@pytest.mark.parametrize("v", VECTORS, ids=[v["id"] for v in VECTORS])
def test_vector(v):
    env = conformance.vector_env(v)
    out = adapter_output(v["uri"], env.get("ZIP321_NETWORK"), env.get("ZIP321_SKIP_ADDRESS_CHECK") == "1")
    res = conformance.compare(v, out, strict_codes=True)
    assert res.passed, res.reason


def test_compare_detects_wrong_answers():
    valid = next(v for v in VECTORS if v["valid"] and v["payments"][0]["amount_zat"])
    invalid = next(v for v in VECTORS if not v["valid"])
    assert not conformance.compare(valid, {"ok": False, "error": "X"}).passed
    assert conformance.compare(valid, {"ok": True}).passed  # acceptance-only adapters are allowed
    wrong = json.loads(json.dumps(adapter_output(valid["uri"])))
    wrong["payments"][0]["amount_zat"] = "1"
    assert not conformance.compare(valid, wrong).passed
    assert not conformance.compare(invalid, {"ok": True, "payments": []}).passed
    loose = conformance.compare(invalid, {"ok": False, "error": "SOMETHING_ELSE"})
    assert loose.passed and loose.code_match is False
    assert not conformance.compare(invalid, {"ok": False, "error": "SOMETHING_ELSE"}, strict_codes=True).passed
    assert not conformance.compare(invalid, {"oops": 1}).passed


def test_select_skips_placeholders_by_default():
    chosen, skipped = conformance.select(VECTORS)
    assert all("placeholder-address" in v["tags"] for v in skipped) and len(skipped) == 2
    only, _ = conformance.select(VECTORS, only_tags=("memo",))
    assert only and all("memo" in v["tags"] for v in only)


def test_builtin_run_all_pass():
    chosen, _ = conformance.select(VECTORS, skip_tags=())
    report = conformance.run(None, chosen)
    assert report.passed == len(chosen) and report.code_stats[0] == report.code_stats[1]


def test_subprocess_adapter_subset():
    """The external-process path, on a mix of valid and invalid vectors."""
    ids = {"zip-valid-two-recipients", "zip-invalid-duplicate-amount", "network-context-mismatch",
           "zip-valid-assets-fixed", "label-utf8", "amount-invalid-１"}
    chosen, _ = conformance.select(VECTORS, skip_tags=(), ids=ids)
    assert len(chosen) == len(ids)
    cmd = f'"{sys.executable}" "{ROOT / "adapters" / "python_adapter.py"}"'
    report = conformance.run(cmd, chosen, jobs=3)
    assert report.passed == len(chosen), [o.reason for o in report.failed]


def test_broken_adapter_is_reported():
    chosen, _ = conformance.select(VECTORS, ids={"address-only"})
    report = conformance.run(f'"{sys.executable}" -c "print(42)"', chosen)
    assert len(report.failed) == 1 and "'ok'" in report.failed[0].reason
    report = conformance.run(f'"{sys.executable}" -c "import sys; sys.exit(3)"', chosen)
    assert len(report.failed) == 1 and report.failed[0].reason.startswith("adapter failed: exit 3")
