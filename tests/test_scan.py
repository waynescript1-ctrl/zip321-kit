"""zip321 scan (secret detection, exposures in logs) and zip321 privacy (what a link reveals)."""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from zip321.encoding import base58check_encode, bech32_encode
from zip321.scan import exit_code, explain_link, scan_paths, scan_text

ROOT = Path(__file__).resolve().parents[1]
# The BIP 39 test mnemonic (all-zero entropy): public, holds nothing.
SEED = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"
SAPLING = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"
T_ADDR = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"
UA = "u1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqcetkxf"

WIF = base58check_encode(b"\x80" + bytes(range(1, 33)) + b"\x01")
WIF_TEST = base58check_encode(b"\xef" + bytes(range(2, 34)))
XSK = bech32_encode("secret-extended-key-test", bytes(169), "bech32")
UFVK = bech32_encode("uview", bytes(range(200)), "bech32m")
XFVK = bech32_encode("zxviewtestsapling", bytes(169), "bech32")
XPRV = base58check_encode(bytes.fromhex("0488ade4") + bytes(74))
SPROUT_SK = base58check_encode(b"\xab\x36" + bytes(32))


def kinds(text, **kw):
    return [(f.severity, f.kind) for f in scan_text(text, **kw)]


def test_seed_phrase_in_a_support_message_across_lines_and_punctuation():
    msg = "hi, my wallet is stuck. words are:\n" + "\n".join(f"{i + 1}. {w}," for i, w in enumerate(SEED.split()))
    found = scan_text(msg, "ticket.txt")
    assert [(f.severity, f.kind, f.line) for f in found] == [("secret", "seed phrase", 2)]
    assert "abandon" not in found[0].format()
    assert exit_code(found) == 1


def test_eleven_words_or_ordinary_english_is_not_a_seed():
    assert kinds(" ".join(SEED.split()[:11])) == []
    assert kinds("the payment went through after we checked the address twice and paid the invoice") == []
    assert kinds(" ".join(SEED.split()[:11]), seed_words=6) == [("secret", "seed phrase")]


@pytest.mark.parametrize("key,severity,kind", [
    (XSK, "secret", "Sapling extended spending key"),
    (XPRV, "secret", "BIP 32 extended private key"),
    (WIF, "secret", "transparent private key (WIF)"),
    (WIF_TEST, "secret", "transparent private key (WIF)"),
    (SPROUT_SK, "secret", "Sprout spending key"),
    (UFVK, "viewing key", "Unified full viewing key"),
    (XFVK, "viewing key", "Sapling extended full viewing key"),
])
def test_keys_in_a_log_line_are_found_and_never_printed(key, severity, kind):
    found = scan_text(f'2026-12-20T03:00:00Z DEBUG wallet init key="{key}" ok')
    assert [(f.severity, f.kind) for f in found] == [(severity, kind)]
    assert key not in found[0].format() and key[6:20] not in found[0].format()
    assert exit_code(found) == 1


def test_a_base58_string_with_a_wrong_checksum_is_not_a_wif():
    bad = WIF[:-1] + ("1" if WIF[-1] != "1" else "2")
    assert kinds(bad) == []


def test_truncated_spending_key_is_still_reported():
    found = scan_text("key=" + XSK[:60])
    assert found[0].kind == "Sapling extended spending key" and "truncated" in found[0].detail


def test_payment_links_and_addresses_are_exposures_not_secrets():
    log = (f"GET /pay?to={T_ADDR} 200\n"
           f"created zcash:{SAPLING}?amount=0.1&memo=T3JkZXIgNDI&label=Coffee\n"
           f"receiver {UA}\n"
           "txid 37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019\n")
    found = scan_text(log, "app.log")
    assert [(f.line, f.severity, f.kind) for f in found] == [
        (1, "exposure", "p2pkh address (test)"),
        (2, "exposure", "payment link"),
        (3, "exposure", "unified address (main)"),
    ]
    assert "memo readable" in found[1].detail and "label/message" in found[1].detail
    assert exit_code(found) == 0 and exit_code(found, strict=True) == 1


def test_lookalike_strings_that_are_not_valid_addresses_are_ignored():
    assert kinds("t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yD u1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq") == []


def test_seed_phrase_hidden_in_a_payment_links_memo():
    memo = base64.urlsafe_b64encode(SEED.encode()).decode().rstrip("=")
    found = scan_text(f"zcash:{SAPLING}?amount=1&memo={memo}")
    assert ("secret", "seed phrase in a payment link's memo") in [(f.severity, f.kind) for f in found]


def test_scan_paths_walks_directories_and_skips_binary_and_git(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "a.log").write_text("key " + WIF + "\n", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text(SEED, encoding="utf-8")
    (tmp_path / "blob.bin").write_bytes(b"\x00" + SEED.encode())
    found = scan_paths([str(tmp_path)])
    assert [(Path(f.source).name, f.kind) for f in found] == [("a.log", "transparent private key (WIF)")]


def run_cli(*args, stdin=""):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    return subprocess.run([sys.executable, "-m", "zip321", *args], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", env=env, cwd=ROOT)


def test_cli_scan_stdin_exit_codes_and_json():
    r = run_cli("scan", "-", stdin=f"user pasted: {SEED}\n")
    assert r.returncode == 1 and "SECRET: seed phrase" in r.stdout and "abandon" not in r.stdout
    r = run_cli("scan", "-", "--json", stdin=f"paid {T_ADDR}\n")
    assert r.returncode == 0 and json.loads(r.stdout)[0]["kind"] == "p2pkh address (test)"
    assert run_cli("scan", "-", "--strict", stdin=f"paid {T_ADDR}\n").returncode == 1
    r = run_cli("scan", "no-such-dir-xyz")
    assert r.returncode == 2 and "no such file" in r.stderr


def test_privacy_explains_transparent_shielded_and_tex():
    t = "\n".join(explain_link(f"zcash:{T_ADDR}?amount=1"))
    assert "transparent address" in t and "public on chain" in t
    s = "\n".join(explain_link(f"zcash:{SAPLING}?amount=0.1&memo=T3JkZXIgNDI"))
    assert "does not show the address, the amount or the memo" in s and "encrypted on chain but readable in the link" in s
    x = "\n".join(explain_link("zcash:textest1s2rt77ggv6q989lr49rkgzmh5slsksa90ej7wz?amount=1"))
    assert "TEX address" in x
    multi = explain_link(f"zcash:?address={SAPLING}&amount=1&address.1={T_ADDR}&amount.1=2")
    assert any("paid together" in line for line in multi)


def test_cli_privacy_refuses_a_broken_link():
    assert run_cli("privacy", f"zcash:{T_ADDR}?amount=1&memo=SGk").returncode == 1
    r = run_cli("privacy", f"zcash:{SAPLING}?amount=0.1")
    assert r.returncode == 0 and "shielded address" in r.stdout
