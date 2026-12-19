"""docs/CONFORMANCE.md sorts every mismatch of the recorded runs by what the ZIP 321 text says.

These tests keep that sorting complete: a new or changed result file with a mismatch nobody classified fails.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("split", ROOT / "tools" / "conformance" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)


def test_every_recorded_mismatch_is_classified():
    reports = split.load()
    assert reports
    for r in reports:
        failed = [o["id"] for o in r["outcomes"] if not o["passed"]]
        missing = [i for i in failed if i not in split.VECTOR_RULE]
        assert not missing, f"{r['parser']}: unclassified {missing}"
        s = split.split(r)
        assert sum(len(v) for v in s.values()) == r["total"] - r["passed"]


def test_rules_are_known_and_used():
    kinds = {k for k, _ in split.KINDS}
    assert all(kind in kinds for kind, _ in split.RULES.values())
    assert set(split.VECTOR_RULE.values()) == set(split.RULES)


def test_classified_vectors_exist():
    import json
    ids = {v["id"] for v in json.loads((ROOT / "zip321" / "vectors" / "zip321-vectors.json")
                                       .read_text(encoding="utf-8"))["vectors"]}
    assert set(split.VECTOR_RULE) <= ids


def test_must_rules_quote_a_requirement():
    for rule, (kind, quote) in split.RULES.items():
        if kind == "must":
            assert "MUST" in quote, rule
