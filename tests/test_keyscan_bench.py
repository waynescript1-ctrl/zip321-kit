"""keyscan-bench (generated leaks and look-alikes), --format github/sarif, and the keyscan tool of the MCP server over stdio."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from zip321.encoding import base58check_decode, bech32_decode, bech32_encode
from zip321.keyscan import Hit, fingerprint, format_github, to_sarif
from zip321.keyscan_bench import DEFAULT_SEED, bip39_window, build_cases, mnemonic, run_bench

ROOT = Path(__file__).resolve().parents[1]
SEED = "abandon " * 11 + "about"
XSK = bech32_encode("secret-extended-key-test", bytes(range(169)), "bech32")


@pytest.fixture(scope="module")
def report():
    return run_bench()


# The history cases commit a key and then delete it, so they need git; without it the bench skips them.
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed: the bench skips its git-history cases")


def test_cases_are_deterministic_and_large_enough():
    a, b = build_cases(DEFAULT_SEED), build_cases(DEFAULT_SEED)
    assert [(c.id, c.files) for c in a] == [(c.id, c.files) for c in b]
    assert sum(c.leak for c in a) >= 100 and sum(not c.leak for c in a) >= 100
    assert build_cases(1)[0].files != a[0].files


def test_cases_cover_every_kind_and_layout():
    cases = build_cases()
    cats = {c.category for c in cases if c.leak}
    for n in (12, 15, 18, 21, 24):
        layouts = {c.layout for c in cases if c.category == f"seed phrase ({n} words)"}
        assert {"plain", "lines", "json", "yaml", "env", "comment", "base64", "hex"} <= layouts
    for kind in ("Sapling extended spending key", "Sapling spending key", "Unified full viewing key",
                 "Unified incoming viewing key", "Sapling extended full viewing key", "Sapling incoming viewing key",
                 "BIP 32 extended private key", "transparent private key (WIF)", "Sprout spending key", "wallet file"):
        assert kind in cats
    assert any(c.history for c in cases)
    neg = {c.category.split(":")[0] for c in cases if not c.leak}
    assert {"broken checksum", "prose", "list-word prose", "public address", "payment link", "txid", "hash"} <= neg


def test_generated_keys_are_valid_and_broken_ones_are_not():
    for c in build_cases():
        for body in c.files.values():
            text = body.decode("utf-8", "replace")
            for m in re.finditer(r"(?:secret-extended-key|secret-spending-key|uview|uivk|zxview|zivk)[a-z-]*1[02-9ac-hj-np-z]{20,}", text):
                ok = True
                try:
                    bech32_decode(m.group())
                except ValueError:
                    ok = False
                assert ok == c.leak, (c.id, c.category)
            if c.category.startswith("broken checksum: BIP 32"):
                key = re.search(r"[xt]prv\w+", text).group()
                with pytest.raises(ValueError):
                    base58check_decode(key)


def test_mnemonic_generator_matches_bip39_checksum():
    import random

    for n in (12, 15, 18, 21, 24):
        w = mnemonic(random.Random(n), n)
        assert len(w) == n and bip39_window(w)
    assert bip39_window(SEED.split())
    assert not bip39_window(("abandon " * 12).split())


@needs_git
def test_bench_finds_every_leak_and_flags_no_lookalike(report):
    k = report["keyscan"]
    assert report["cases"] >= 200
    assert k["leaks"] >= 100 and k["negatives"] >= 100
    assert (k["found"], k["missed"], k["false_positives"]) == (k["leaks"], 0, 0), report["text"]
    hist = [d for d in report["detail"] if d["history"]]
    assert hist and all(any(f.get("in_history") for f in d["found"]) for d in hist)


def test_bench_report_holds_no_secret(report):
    blob = json.dumps({k: v for k, v in report.items() if k != "text"})
    for c in build_cases():
        for body in c.files.values():
            for tok in re.findall(r"[A-Za-z0-9+/=_-]{40,}", body.decode("utf-8", "replace")):
                assert tok not in blob, c.id


@needs_git
def test_committed_bench_run_matches_a_fresh_run(report):
    stored = json.loads((ROOT / "docs" / "runs" / "keyscan-bench-2026-12-20.json").read_text(encoding="utf-8"))
    for key in ("leaks", "found", "missed", "negatives", "false_positives", "leaks_by_category", "negatives_by_category"):
        assert stored["keyscan"][key] == report["keyscan"][key], key
    txt = (ROOT / "docs" / "runs" / "keyscan-bench-2026-12-20.txt").read_text(encoding="utf-8")
    assert txt.splitlines()[1] == report["text"].splitlines()[1]
    if isinstance(report["other_scanners"], str):
        assert "neither gitleaks nor trufflehog" in txt


@needs_git
def test_readme_states_the_bench_numbers(report):
    k = report["keyscan"]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"{k['found']}/{k['leaks']} leaks found, {k['false_positives']}/{k['negatives']} look-alikes flagged" in readme


# ---------------------------------------------------------------- --format github / sarif


def test_github_annotations_escape_and_never_hold_the_key():
    hits = [Hit("dir,a/x:y.env", 3, "seed phrase", fingerprint(SEED)),
            Hit("old.txt", 1, "Sapling extended spending key", fingerprint(XSK), commit="abc1234"),
            Hit("backups/wallet.dat", 0, "wallet file", fingerprint(b"\x00"))]
    lines = format_github(hits)
    assert lines[0] == f"::error file=dir%2Ca/x%3Ay.env,line=3,title=zip321 keyscan::seed phrase {fingerprint(SEED)}"
    assert "in commit abc1234" in lines[1]
    assert ",line=1," in lines[2]
    assert format_github(hits[:1], "sub/dir")[0].startswith("::error file=sub/dir/dir%2Ca")
    assert all(SEED not in x and XSK not in x for x in lines)


def run_keyscan(path, *flags):
    return subprocess.run([sys.executable, "-m", "zip321", "keyscan", str(path), *flags],
                          capture_output=True, text=True, encoding="utf-8")


def test_cli_format_github_and_sarif(tmp_path):
    (tmp_path / "a.env").write_text(f"X=1\nKEY={XSK}\n", encoding="utf-8")
    gh = run_keyscan(tmp_path, "--format", "github")
    assert gh.returncode == 1
    assert gh.stdout.splitlines()[0] == f"::error file=a.env,line=2,title=zip321 keyscan::Sapling extended spending key {fingerprint(XSK)}"
    sarif = run_keyscan(tmp_path, "--format", "sarif")
    assert sarif.returncode == 1
    doc = json.loads(sarif.stdout)
    assert doc["version"] == "2.1.0"
    res = doc["runs"][0]["results"]
    assert len(res) == 1 and res[0]["locations"][0]["physicalLocation"]["region"]["startLine"] == 2
    assert res[0]["ruleId"] in {r["id"] for r in doc["runs"][0]["tool"]["driver"]["rules"]}
    assert XSK not in sarif.stdout and XSK not in gh.stdout
    (tmp_path / "a.env").write_text("X=1\n", encoding="utf-8")
    clean = run_keyscan(tmp_path, "--format", "sarif")
    assert clean.returncode == 0 and json.loads(clean.stdout)["runs"][0]["results"] == []


def test_sarif_rules_one_per_kind():
    doc = to_sarif([Hit("a", 1, "seed phrase", "x:1"), Hit("b", 2, "seed phrase", "y:2"), Hit("c", 3, "wallet file", "z:3")])
    assert [r["id"] for r in doc["runs"][0]["tool"]["driver"]["rules"]] == ["zcash-seed-phrase", "zcash-wallet-file"]


def test_ci_doc_has_the_github_actions_snippet():
    ci = (ROOT / "docs" / "CI.md").read_text(encoding="utf-8")
    assert "python -m zip321 keyscan . --history --format github" in ci
    assert "github/codeql-action/upload-sarif" in ci and "--format sarif" in ci


# ---------------------------------------------------------------- MCP over stdio


def _mcp(root, messages):
    proc = subprocess.run([sys.executable, "-m", "zip321", "mcp", "--keyscan-root", str(root)],
                          input="".join(json.dumps(m) + "\n" for m in messages), capture_output=True, text=True,
                          encoding="utf-8", timeout=120, cwd=ROOT)
    assert proc.returncode == 0, proc.stderr
    return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]


def test_mcp_keyscan_over_stdio(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "conf.yml").write_text(f"key: {XSK}\n", encoding="utf-8")
    (tmp_path / "clean.txt").write_text("hello\n", encoding="utf-8")
    call = lambda i, a: {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "keyscan", "arguments": a}}  # noqa: E731
    replies = _mcp(tmp_path, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        call(3, {}),
        call(4, {"path": "clean.txt"}),
        call(5, {"text": f"my backup: {SEED}"}),
        call(6, {"path": "../"}),
        call(7, {"path": "x", "text": "y"}),
        call(8, {"text": "nothing here"}),
    ])
    by_id = {r["id"]: r for r in replies}
    assert len(replies) == 8  # the notification gets no reply
    assert "keyscan" in by_id[1]["result"]["instructions"]
    assert [t["name"] for t in by_id[2]["result"]["tools"]] == ["keyscan"]
    r3 = by_id[3]["result"]["structuredContent"]
    assert r3["verdict"] == "LEAKS"
    assert r3["findings"] == [{"path": "src/conf.yml", "line": 1, "kind": "Sapling extended spending key",
                               "fingerprint": fingerprint(XSK)}]
    assert by_id[4]["result"]["structuredContent"]["verdict"] == "CLEAN"
    r5 = by_id[5]["result"]["structuredContent"]
    assert r5["verdict"] == "LEAKS" and r5["findings"][0]["kind"] == "seed phrase" and r5["findings"][0]["path"] == "<text>"
    assert by_id[6]["result"]["isError"] and "outside" in by_id[6]["result"]["content"][0]["text"]
    assert by_id[7]["result"]["isError"]
    assert by_id[8]["result"]["structuredContent"]["verdict"] == "CLEAN"
    out = json.dumps(replies)
    assert XSK not in out and SEED not in out


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_mcp_keyscan_history(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.org",
                        "-c", "commit.gpgsign=false", *a], check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "k.env").write_text(f"K={XSK}\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-q", "-m", "a")
    git("rm", "-q", "k.env")
    git("commit", "-q", "-m", "b")
    (tmp_path / "README.md").write_text("x\n", encoding="utf-8")
    replies = _mcp(tmp_path, [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "keyscan", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "keyscan", "arguments": {"history": True}}},
    ])
    assert replies[0]["result"]["structuredContent"]["verdict"] == "CLEAN"
    hist = replies[1]["result"]["structuredContent"]
    assert hist["verdict"] == "LEAKS" and hist["findings"][0]["commit"]


def test_mcp_keyscan_not_listed_without_root():
    from zip321.mcp import Server

    assert Server(None).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"] == []
    r = Server(None).handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "keyscan", "arguments": {}}})
    assert r["error"]["code"] == -32602
