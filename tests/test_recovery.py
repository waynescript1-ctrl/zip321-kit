"""recovery-check: BIP 39 words, checksum and length against the official vectors; the phrase is never printed."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from zip321 import cli, recovery
from zip321.recovery import check_birthday, check_phrase, checksum_ok, normalize, to_seed, wordlist

ROOT = Path(__file__).resolve().parents[1]
VECTORS = json.loads((ROOT / "tests" / "data" / "bip39-vectors-english.json").read_text(encoding="utf-8"))["english"]


def _entropy(words):
    bits = 0
    for w in words:
        bits = (bits << 11) | wordlist().index(w)
    cs = len(words) * 11 // 33
    return (bits >> cs).to_bytes((len(words) * 11 - cs) // 8, "big")


@pytest.mark.parametrize("entropy,mnemonic,seed,_xprv", VECTORS)
def test_official_vectors_pass_and_give_the_reference_seed(entropy, mnemonic, seed, _xprv):
    words = normalize(mnemonic)
    assert checksum_ok([wordlist().index(w) for w in words])
    assert _entropy(words).hex() == entropy
    assert to_seed(words, "TREZOR").hex() == seed
    res = check_phrase(mnemonic)
    assert res.ok, res.format()


def test_vectors_cover_every_length():
    assert {len(v[1].split()) for v in VECTORS} == {12, 18, 24}
    assert len(VECTORS) == 24


def _checks(res):
    return {c.what: c.status for c in res.checks}


def test_a_changed_word_breaks_the_checksum():
    m = VECTORS[3][1].split()  # 12 words
    for alt in ("abandon", "zoo", "legal"):
        if alt == m[5]:
            continue
        t = m[:]
        t[5] = alt
        idx = [wordlist().index(w) for w in t]
        assert _checks(check_phrase(" ".join(t)))["checksum"] == ("PASS" if checksum_ok(idx) else "FAIL")


def test_unknown_word_is_reported_by_position_only():
    m = VECTORS[0][1].split()
    m[2] = "abandn"
    res = check_phrase(" ".join(m))
    words = [c for c in res.checks if c.what == "words"][0]
    assert words.status == "FAIL" and "position(s) 3" in words.detail and "abandn" not in words.detail
    assert "first 4 letters fit one word" in words.detail
    assert _checks(res)["checksum"] == "WARN"


def test_wrong_length_fails():
    assert _checks(check_phrase(" ".join(["abandon"] * 13)))["length"] == "FAIL"
    assert _checks(check_phrase(" ".join(["abandon"] * 11 + ["about"])))["length"] == "PASS"


def test_adjacent_swap_is_suggested_by_position():
    words = VECTORS[1][1].split()  # 12 words, valid
    found = False
    for i in range(len(words) - 1):
        t = words[:]
        t[i], t[i + 1] = t[i + 1], t[i]
        if t == words:
            continue
        res = check_phrase(" ".join(t))
        c = [x for x in res.checks if x.what == "checksum"][0]
        if c.status == "FAIL":
            assert f"{i + 1}-{i + 2}" in c.detail
            found = True
            break
    assert found


def test_case_and_spacing_are_normalized():
    m = VECTORS[0][1]
    assert check_phrase("  " + m.upper().replace(" ", "\n\t ") + "\n").ok


def test_birthday_rules():
    assert _checks(check_birthday(419_199, "main"))["birthday"] == "FAIL"
    assert _checks(check_birthday(419_200, "main"))["birthday"] == "PASS"
    assert _checks(check_birthday(279_999, "test"))["birthday"] == "FAIL"
    r = check_birthday(4_800_000, "test", tip=4_765_000)
    assert _checks(r)["birthday vs tip"] == "FAIL"
    r = check_birthday(4_762_577, "test", tip=4_765_000, first_rx=4_762_000)
    assert _checks(r)["birthday vs first payment"] == "FAIL"
    r = check_birthday(4_762_577, "test", tip=4_765_000, first_rx=4_763_020)
    assert r.ok
    assert _checks(check_birthday(None, "main", tip=3_695_000))["birthday"] == "WARN"
    assert "before NU5" in check_birthday(1_000_000, "main").checks[0].detail


def _run(argv, stdin=""):
    return subprocess.run([sys.executable, "-m", "zip321", *argv], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", cwd=ROOT)


def test_cli_output_does_not_depend_on_the_words():
    """Every valid phrase of one length gives the same report, byte for byte: nothing of the phrase gets out."""
    by_len = {}
    for vec in VECTORS:
        for extra in ([], ["--json"]):
            p = _run(["recovery-check", "--phrase-file", "-", "--birthday", "3000000", "--tip", "3695000", *extra],
                     vec[1])
            assert p.returncode == 0, p.stdout + p.stderr
            by_len.setdefault((len(vec[1].split()), tuple(extra)), set()).add(p.stdout + p.stderr)
            assert vec[0] not in p.stdout and vec[2] not in p.stdout
            assert " ".join(vec[1].split()[:2]) not in p.stdout
    assert len(by_len) == 6 and all(len(v) == 1 for v in by_len.values())


def test_cli_bad_phrase_exit_1_and_no_words(tmp_path):
    words = VECTORS[5][1].split()
    words[0], words[1] = "zzzz", words[0]
    f = tmp_path / "backup.txt"
    f.write_text(" ".join(words), encoding="utf-8")
    p = _run(["recovery-check", "--phrase-file", str(f)])
    assert p.returncode == 1
    assert "zzzz" not in p.stdout and words[1] not in p.stdout.split()


def test_cli_needs_something_to_check():
    assert cli.main(["recovery-check"]) == 2


def test_cli_birthday_only_and_live_tip_with_a_fake(monkeypatch, capsys):
    from zip321 import monitor

    monkeypatch.setattr(monitor, "get_latest_block", lambda *a, **k: {"height": 4_765_000, "hash": "00"})
    monkeypatch.setattr(monitor, "get_transaction", lambda *a, **k: {"height": 4_763_020, "size": 9000})
    code = cli.main(["recovery-check", "--network", "test", "--birthday", "4762577", "--live",
                     "--first-txid", "37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019"])
    out = capsys.readouterr().out
    assert code == 0 and "4765000" in out and "4763020" in out


def test_the_phrase_is_not_accepted_on_the_command_line():
    with pytest.raises(SystemExit):
        cli.main(["recovery-check", VECTORS[0][1]])


def test_lengths_constant():
    assert recovery.LENGTHS == (12, 15, 18, 21, 24)
