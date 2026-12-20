"""The vector counts written in README.md are the counts of zip321/vectors/zip321-vectors.json."""

import json
import re
from pathlib import Path

import pytest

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


def test_single_file_size_in_readme():
    size = (ROOT / "dist" / "zip321-kit.html").stat().st_size
    assert f"`dist/zip321-kit.html`** (one file, {round(size / 1024)} KiB;" in README


def _quickstart():
    return README.split("## Quickstart", 1)[1].split("\n## ", 1)[0]


def test_quickstart_copies_as_written():
    q = _quickstart()
    assert "git clone https://github.com/waynescript1-ctrl/zip321-kit.git" in q
    assert "python3 -m venv .venv && . .venv/bin/activate" in q
    assert "py -m venv .venv" in q and ".venv\\Scripts\\activate" in q
    commands = re.findall(r"python -m zip321 [^`\n]+", q)
    assert len(commands) >= 5
    for cmd in commands:
        assert "<" not in cmd and "|" not in cmd.split('"')[-1], cmd


def test_pytest_count_in_readme(request):
    """The README states how many tests a full run collects; checked only when this run is the full suite."""
    opt = request.config.option
    files = {p.name for p in (ROOT / "tests").glob("test_*.py")}
    ran = {Path(str(item.fspath)).name for item in request.session.items}
    if (ran != files or getattr(opt, "keyword", "") or getattr(opt, "markexpr", "")
            or getattr(opt, "lf", False) or getattr(opt, "deselect", None)):
        pytest.skip("not a full run: the count is checked on `python -m pytest -q`")
    total = len(request.session.items)
    assert f"`pytest` collects **{total} tests**" in README
    assert f"{total} passed with every optional part present" in README
    assert f"{total - 6} passed, 6 skipped" in README
    assert f"{total - 3} passed, 3 skipped" in README
    guard_tests = sum(Path(str(item.fspath)).name == "test_guard.py" for item in request.session.items)
    assert f"{guard_tests} tests in `tests/test_guard.py`" in (ROOT / "docs" / "GUARD.md").read_text(encoding="utf-8")


def test_comparison_states_the_same_count():
    m = re.search(r"`pytest` collects \*\*(\d+) tests\*\*", README)
    assert m
    comparison = (ROOT / "docs" / "COMPARISON.md").read_text(encoding="utf-8")
    assert f"`python -m pytest -q`: {m.group(1)} tests, all passed" in comparison


def test_scan_docs_counts_in_readme():
    from zip321.scan import scan_paths

    found = scan_paths([str(ROOT / "docs")])
    secrets = sum(f.severity != "exposure" for f in found)
    stated = re.search(r"\| last line `(\d+) secret\(s\) or viewing key\(s\), (\d+) exposure\(s\)`", README)
    assert stated, "README no longer states what scan docs finds"
    assert (int(stated.group(1)), int(stated.group(2))) == (secrets, len(found) - secrets)
