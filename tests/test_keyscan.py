"""zip321 keyscan: secrets in a working tree and in git history, never printed, allowlist by fingerprint."""

import base64
import shutil
import subprocess
import sys

import pytest

from zip321.encoding import bech32_encode
from zip321.keyscan import fingerprint, keyscan

SEED = "abandon " * 11 + "about"  # public BIP 39 test mnemonic, valid checksum
XSK = bech32_encode("secret-extended-key-test", bytes(range(169)), "bech32")

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")
    return repo


def run(path, *flags):
    return subprocess.run([sys.executable, "-m", "zip321", "keyscan", str(path), *flags],
                          capture_output=True, text=True, encoding="utf-8")


def test_key_committed_then_deleted_is_found_only_with_history(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "config.txt").write_text(f"key = {XSK}\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "add config")
    git(repo, "rm", "-q", "config.txt")
    git(repo, "commit", "-q", "-m", "remove config")

    plain = run(repo)
    assert plain.returncode == 0, plain.stdout
    hist = run(repo, "--history")
    assert hist.returncode == 1
    assert "config.txt:1: Sapling extended spending key" in hist.stdout
    assert fingerprint(XSK) in hist.stdout
    commit = subprocess.run(["git", "-C", str(repo), "log", "--format=%h", "-n1", "HEAD~1"],
                            capture_output=True, text=True).stdout.strip()
    assert hist.stdout.startswith(commit + " ")
    assert XSK not in hist.stdout and XSK[20:40] not in hist.stdout


def test_seed_phrase_is_found(tmp_path):
    (tmp_path / "notes.txt").write_text(f"backup:\n{SEED.replace(' ', chr(10))}\n", encoding="utf-8")
    hits, _ = keyscan(str(tmp_path))
    assert [(h.path, h.line, h.kind) for h in hits] == [("notes.txt", 2, "seed phrase")]


def test_base64_wrapped_seed_phrase_is_found(tmp_path):
    blob = base64.b64encode(SEED.encode()).decode()
    (tmp_path / "env").write_text(f"WALLET_SEED={blob}\n", encoding="utf-8")
    hits, _ = keyscan(str(tmp_path))
    assert [(h.kind, h.fingerprint) for h in hits] == [("seed phrase (base64/hex-wrapped)", fingerprint(SEED))]
    hexblob = SEED.encode().hex()
    (tmp_path / "env").write_text(f"WALLET_SEED={hexblob}\n", encoding="utf-8")
    assert [h.kind for h in keyscan(str(tmp_path))[0]] == ["seed phrase (base64/hex-wrapped)"]


def test_random_non_checksummed_strings_are_not_flagged(tmp_path):
    broken = XSK[:-1] + ("q" if XSK[-1] != "q" else "p")
    wrong_seed = "abandon " * 12  # 12 list words, checksum invalid
    prose = "true true true true true false false false false true true true and none"
    (tmp_path / "a.txt").write_text(f"{broken}\nuviewtest1{'q' * 80}\n{wrong_seed}\nxyzzy\n{prose}\n", encoding="utf-8")
    hits, _ = keyscan(str(tmp_path))
    assert hits == []
    assert run(tmp_path).returncode == 0


def test_output_never_contains_the_key(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "seed.txt").write_text(SEED + "\n", encoding="utf-8")
    (repo / "k.txt").write_text(XSK + "\n", encoding="utf-8")
    (repo / "b.txt").write_text(base64.b64encode(SEED.encode()).decode() + "\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "oops")
    r = run(repo, "--history")
    assert r.returncode == 1
    assert "abandon abandon" not in r.stdout and "about" not in r.stdout
    assert XSK[6:] not in r.stdout and XSK[10:30] not in r.stdout
    assert base64.b64encode(SEED.encode()).decode()[6:30] not in r.stdout
    assert r.stdout.count(fingerprint(SEED)) == 2  # seed.txt and b.txt, each once (history repeats are folded)


def test_wallet_file_by_name(tmp_path):
    (tmp_path / "wallet.dat").write_bytes(b"\x00\x05\x31\x62" + bytes(60))
    hits, _ = keyscan(str(tmp_path))
    assert [h.kind for h in hits] == ["wallet file"]


def test_allowlist_by_fingerprint(tmp_path):
    (tmp_path / "fixture.txt").write_text(SEED + "\n", encoding="utf-8")
    assert run(tmp_path).returncode == 1
    (tmp_path / ".zip321-keyscan-allow").write_text(f"# public test mnemonic\n{fingerprint(SEED)}\n", encoding="utf-8")
    r = run(tmp_path)
    assert r.returncode == 0
    assert "0 finding(s) in the working tree, 1 allowlisted" in r.stdout
    (tmp_path / "other.txt").write_text(XSK + "\n", encoding="utf-8")
    assert run(tmp_path).returncode == 1


def test_missing_path_exits_2(tmp_path):
    assert run(tmp_path / "nope").returncode == 2
