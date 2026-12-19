"""The vector counts written in README.md are the counts of zip321/vectors/zip321-vectors.json."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
DATA = json.loads((ROOT / "zip321" / "vectors" / "zip321-vectors.json").read_text(encoding="utf-8"))
VECTORS = DATA["vectors"]


def test_vector_counts_in_readme():
    total = len(VECTORS)
    valid = sum(v["valid"] for v in VECTORS)
    placeholders = sum("placeholder-address" in v["tags"] for v in VECTORS)
    pr = sum("unstoppable-pr" in v["tags"] for v in VECTORS)
    assert total == DATA["count"]
    assert f"holds {total} vectors ({valid} valid, {total - valid} invalid)" in README
    assert f"passed {total - placeholders}/{total - placeholders}, failed 0, skipped {placeholders}" in README
    assert f"the {placeholders} skipped of the {total} vectors" in README
    assert f"`{total}/{total}` with `--include-placeholders`" in README
    assert f"tag `unstoppable-pr`, {pr} vectors" in README
    assert f"({total} vectors against the built-in parser, {placeholders} of them" in README
