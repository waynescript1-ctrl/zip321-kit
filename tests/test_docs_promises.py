"""What README.md, SECURITY.md and docs/SDK_EXAMPLES.*.md promise is there and runs as written."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
SECURITY = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
VECTOR_IDS = {v["id"] for v in json.loads((ROOT / "zip321" / "vectors" / "zip321-vectors.json")
                                          .read_text(encoding="utf-8"))["vectors"]}
TEX_IDS = {c["id"] for c in json.loads((ROOT / "tools" / "conformance" / "tex" / "tex-vectors.json")
                                       .read_text(encoding="utf-8"))["cases"]}
TEST_NAMES = {m for p in (ROOT / "tests").glob("test_*.py")
              for m in re.findall(r"^def (test_\w+)", p.read_text(encoding="utf-8"), re.M)}

# The Category VI page (buildz.cash/category/developer-tools-infrastructure), read 2026-12-20, in its order.
IDEAS = ["Wallet compatibility", "Wallet connection", "Local development", "Payment request compatibility",
         "FROST interoperability", "Infrastructure decentralization", "Infrastructure monitoring",
         "Privacy diagnostics", "Secret detection", "Wallet recovery", "Localization", "Network upgrades"]
RESOURCES = ["Building Zcash End-to-End", "Zcash Wallet Adapter", "TEX Address Compatibility",
             "Interoperable FROST Co-signing", "Zcash Wallet Devtools Proposal", "Zero-indexer", "Create-zcash-app",
             "Nodes and Light-wallet Services", "Zcash Wallet Libraries", "ZIP-321", "Nym × Zcash Integration Guide",
             "Zcash Testnet"]


def _section(text, title):
    return text.split(title, 1)[1].split("\n## ", 1)[0]


def test_category_table_has_every_idea_and_resource_in_page_order():
    sec = _section(README, "## Category VI: what the category asks and where it is")
    rows = [line for line in sec.splitlines() if line.startswith("| **")]
    names = [re.match(r"\| \*\*(.+?)\.?\*\*", r).group(1) for r in rows]
    assert names == IDEAS + RESOURCES
    for r in rows:
        cell = r.rstrip(" |").rsplit(" | ", 1)[1]
        assert cell.strip(), r


def test_screenshots_exist_and_have_alt_text():
    shots = re.findall(r"!\[([^\]]*)\]\((docs/screens/[^)]+)\)", README)
    assert len(shots) == 7
    for alt, path in shots:
        assert len(alt) > 40, path
        assert (ROOT / path).stat().st_size > 10_000, path


def test_ci_badge_and_security_link():
    assert "actions/workflows/tests.yml/badge.svg" in README.split("## ", 1)[0]
    assert "[SECURITY.md](SECURITY.md)" in README


def test_security_names_real_tests_vectors_and_files():
    for name in re.findall(r"`(test_\w+\*?)`", SECURITY):
        if name.endswith("*"):
            assert any(t.startswith(name[:-1]) for t in TEST_NAMES), name
        else:
            assert name in TEST_NAMES, name
    for cell in re.findall(r"vectors? (`[^|]+)", SECURITY):
        for vid in re.findall(r"`([^`]+)`", cell):
            if not vid.startswith(("test_", "python")) and "/" not in vid:
                assert vid in VECTOR_IDS or vid in TEX_IDS, vid
    for link in re.findall(r"\]\(((?:docs|tests|tools|zip321)/[^)#]+)", SECURITY):
        assert (ROOT / link).exists(), link
    assert "github.com/waynescript1-ctrl/zip321-kit/issues" in SECURITY


def run(cmd):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
    args = re.findall(r'"[^"]*"|\S+', cmd)
    args = [a[1:-1] if a.startswith('"') else a for a in args]
    assert args[0] == "python"
    return subprocess.run([sys.executable, *args[1:]], capture_output=True, text=True, encoding="utf-8",
                          env=env, cwd=ROOT, timeout=120)


def _check_table():
    sec = _section(README, "## Check it yourself: command → what you should see")
    for line in sec.splitlines():
        m = re.match(r"\| `(python [^`]+)` \| (.+) \|$", line)
        if m and "pytest" not in m.group(1):
            yield m.group(1), m.group(2)


@pytest.mark.parametrize("cmd,expect", list(_check_table()))
def test_check_it_yourself_rows(cmd, expect):
    r = run(cmd)
    code = int(re.search(r"\[(\d)\]", expect).group(1))
    assert r.returncode == code, (cmd, r.stdout[-500:], r.stderr[-500:])
    for quoted in re.findall(r"`([^`]+)`", expect):
        if quoted.startswith("docs/") or quoted.startswith('"'):
            continue
        assert quoted in r.stdout, (cmd, quoted)


def test_check_table_covers_the_quickstart_promises():
    cmds = [c for c, _ in _check_table()]
    assert len(cmds) >= 8


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_sdk_examples_run(lang):
    text = (ROOT / "docs" / f"SDK_EXAMPLES.{lang}.md").read_text(encoding="utf-8")
    code = re.search(r"```python\n(.+?)```", text, re.S).group(1)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8",
                         env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8"), cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip() == "0.1", out.stderr
    # lint of the dangerous link, scan of docs/ (the published testnet viewing key) and the 20-line parser's
    # conformance run all exit 1 on purpose
    expected = {"lint": 1, "conformance": 1, "scan": 1, "walletconnect": 0}
    cmds = [c.split("#")[0].strip() for c in re.findall(r"^python -m zip321 [^\n]+", text, re.M)]
    ran = set()
    for cmd in cmds:
        sub = cmd.split()[3]
        if "<" in cmd or sub not in expected or "my_adapter" in cmd:
            continue
        if "node" in cmd.split() and shutil.which("node") is None:
            continue
        assert run(cmd).returncode == expected[sub], cmd
        ran.add(sub)
    assert {"lint", "scan", "walletconnect"} <= ran
