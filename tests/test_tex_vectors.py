"""cryppit's ZIP 320 TEX vectors (tools/conformance/tex): both parsers agree, and the docs say so."""

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "tools" / "conformance" / "tex"
spec = importlib.util.spec_from_file_location("run_tex", HERE / "run_tex.py")
run_tex = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_tex)

DATA = json.loads((HERE / "tex-vectors.json").read_text(encoding="utf-8"))
COUNTED = sum(not c.get("optional") for c in DATA["cases"])


def test_vector_file_is_the_published_one():
    assert DATA["name"] == "ZIP 320 TEX address test vectors" and DATA["version"] == 3
    assert len(DATA["cases"]) == 35 and COUNTED == 33
    assert "Cryppit" in (HERE / "LICENSE").read_text(encoding="utf-8")


def test_python_parser_agrees_with_every_counted_case():
    rows = run_tex.run()
    bad = [r["id"] for r in rows if not r["optional"] and not r["agrees"]]
    assert bad == []


def test_regtest_cases_are_the_only_optional_ones_and_we_reject_them():
    rows = {r["id"]: r for r in run_tex.run()}
    optional = {i for i, r in rows.items() if r["optional"]}
    assert optional == {"zip320-key-regtest", "regtest-tm-to-texregtest"}
    assert not any(rows[i]["ours"]["valid"] for i in optional)


def test_tex_with_memo_is_refused_in_a_payment_request():
    rows = {r["id"]: r for r in run_tex.run()}
    assert rows["zip321-tex-with-memo"]["ours"] == {"valid": False, "error": "MEMO_ON_TRANSPARENT"}
    assert rows["zip321-tex-memo-at-index-1"]["ours"]["error"] == "MEMO_ON_TRANSPARENT"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_web_parser_agrees_with_every_counted_case():
    rows = run_tex.run(js=True)
    assert [r["id"] for r in rows if not r["optional"] and not r["agrees"]] == []


def test_recorded_results_and_docs_match():
    for name in ("zip321-kit-python.json", "zip321-kit-web-zip321-js.json"):
        rec = json.loads((HERE / "results" / name).read_text(encoding="utf-8"))
        assert (rec["agree"], rec["counted"], rec["optional"]) == (COUNTED, COUNTED, 2)
    doc = (ROOT / "docs" / "CONFORMANCE.md").read_text(encoding="utf-8")
    assert f"agree {COUNTED}/{COUNTED}" in doc
