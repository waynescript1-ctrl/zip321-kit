"""The recorded runs of Zodl Android's ZIP 321 library and of the crate builds the Kotlin and Swift SDKs pin.

The runs themselves need a JDK, cargo and network access (docs/CONFORMANCE.md, "Reproduce"); these tests
check that the recorded result files and the numbers written in the docs agree.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "tools" / "conformance" / "results"
DOC = (ROOT / "docs" / "CONFORMANCE.md").read_text(encoding="utf-8")
VECTORS = json.loads((ROOT / "zip321" / "vectors" / "zip321-vectors.json").read_text(encoding="utf-8"))["vectors"]


def _load(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def _verdicts(report):
    return {o["id"]: o["passed"] for o in report["outcomes"]}


def test_every_vector_was_run():
    ids = {v["id"] for v in VECTORS}
    for name in ("org-zecdev-zip321-1-0-2-kotlin-zodl-android.json",
                 "zip321-crate-0-9-0-rust-android-sdk-backend.json",
                 "zip321-crate-0-9-0-rc-1-rust-swift-sdk-backend.json"):
        r = _load(name)
        assert set(_verdicts(r)) == ids and r["total"] == len(ids)
        assert r["passed"] == sum(_verdicts(r).values())


def test_zodl_android_library_numbers_in_doc():
    r = _load("org-zecdev-zip321-1-0-2-kotlin-zodl-android.json")
    assert f"Zodl Android's parser): {r['passed']}/{r['total']}" in DOC
    outcome = {o["id"]: o for o in r["outcomes"]}["amount-invalid-1e3"]
    assert outcome["output"]["ok"] and outcome["output"]["payments"][0]["amount_zat"] == "100000000000"


def test_sdk_crate_builds_agree_and_differ_from_0_11_as_documented():
    android = _verdicts(_load("zip321-crate-0-9-0-rust-android-sdk-backend.json"))
    swift = _verdicts(_load("zip321-crate-0-9-0-rc-1-rust-swift-sdk-backend.json"))
    current = _verdicts(_load("zip321-crate-0-11-0-rust.json"))
    assert android == swift
    assert f"(Kotlin and Swift SDKs): {sum(android.values())}/{len(android)} each" in DOC
    assert sorted(k for k in current if current[k] != android[k]) == ["addr-sprout", "addr-ua-rev2-tu-transparent"]
    assert not any(android[k] and not current[k] for k in current)
