"""The Unstoppable KZ fork's result in docs/CONFORMANCE.md: 127/147 and no MUST broken.

The numbers come from tools/conformance/fork/unstoppable-kz-56ff1d4a5.json, a copy of the lists in the fork's
own test (Zip321ConformanceTest). These tests check that the copy is about this vector file, that its lists are
complete and disjoint, and that this repository's own sorting (tools/conformance/split.py) puts none of the
fork's mismatches under a MUST, while the 17 MUST vectors of the recorded run before the fix all agree now.
"""

import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORK = ROOT / "tools" / "conformance" / "fork" / "unstoppable-kz-56ff1d4a5.json"
VECTORS = ROOT / "zip321" / "vectors" / "zip321-vectors.json"
BEFORE = ROOT / "tools" / "conformance" / "results" / "unstoppable-wallet-addressuriparser.json"

spec = importlib.util.spec_from_file_location("split", ROOT / "tools" / "conformance" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

fork = json.loads(FORK.read_text(encoding="utf-8"))
not_agreeing = fork["refused_on_purpose"] + fork["address_left_to_sdk"] + fork["known_mismatches"]


def kind(vector_id: str) -> str:
    return split.RULES[split.VECTOR_RULE[vector_id]][0]


def test_fork_ran_this_vector_file():
    assert hashlib.sha256(VECTORS.read_bytes()).hexdigest() == fork["vectors_sha256"]
    ids = {v["id"] for v in json.loads(VECTORS.read_text(encoding="utf-8"))["vectors"]}
    assert len(ids) == fork["total"] == 147
    assert set(not_agreeing) <= ids
    assert len(set(not_agreeing)) == len(not_agreeing)  # each vector in one list only


def test_fork_passes_127_with_no_must_broken():
    assert fork["total"] - len(not_agreeing) == 127
    kinds = [kind(i) for i in not_agreeing]
    assert kinds.count("must") == 0
    assert (kinds.count("should"), kinds.count("reading")) == (16, 4)


def test_the_17_must_vectors_of_the_run_before_agree_in_the_fork():
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    assert (before["passed"], before["total"]) == (100, 147)
    must = [i for i in split.split(before).get("must", [])]
    assert len(must) == 17
    assert not set(must) & set(not_agreeing)


def test_fork_column_of_the_group_table_matches_the_lists():
    vectors = json.loads(VECTORS.read_text(encoding="utf-8"))["vectors"]
    doc = (ROOT / "docs" / "CONFORMANCE.md").read_text(encoding="utf-8")
    header = next(ln for ln in doc.splitlines() if ln.startswith("| vector group | n |"))
    col = [c.strip() for c in header.strip("|").split("|")].index(
        "Unstoppable KZ fork at `56ff1d4a5` (after the fix) ¹")
    rows = {}
    for ln in doc.split(header, 1)[1].splitlines()[2:]:
        if not ln.startswith("|"):
            break
        cells = [c.strip().strip("*") for c in ln.strip("|").split("|")]
        rows[cells[0]] = cells[col]
    bad = set(not_agreeing)
    for group, cell in rows.items():
        if group == "valid vectors accepted":
            vs = [v for v in vectors if v["valid"]]
        elif group == "invalid vectors rejected":
            vs = [v for v in vectors if not v["valid"]]
        else:
            vs = [v for v in vectors if group == "all" or group in v["tags"]]
        assert cell == f"{sum(v['id'] not in bad for v in vs)}/{len(vs)}", group
    assert len(rows) == 16
