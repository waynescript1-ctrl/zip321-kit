"""`python -m zip321 attacks`, the lookalike-address and secret-in-memo checks of check-invoice."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

from zip321 import Payment, build
from zip321.attacks import POISON_COUNTER, SHOP, STRANGER, cases, format_table, poisoned_address, run
from zip321.guard import lookalike, looks_like, memo_secret
from zip321.invoice import check_invoice, format_report

ROOT = Path(__file__).resolve().parents[1]
RESULTS = {r.case.name: r for r in run()}
CAFE = "utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa"
CAFE_LOOKALIKE = "utest179hywevhzr9ne934u27uzfxmkulquw0ygg5pcfffph4zmsszpgm085p7svt7jz7ftrn9ynhqgvlf4j8st4qcr4wnts425nwaxs98hmjt"
SEED24 = " ".join(["legal", "winner", "thank", "year", "wave", "sausage", "worth", "useful"] * 3)


def _uri(addr: str, amount: int = 5_000_000, memo: str | None = None) -> str:
    return build([Payment(addr, amount, None if memo is None else memo.encode())])


TRICKS = [c.name for c in cases() if c.trick]
HONEST = [c.name for c in cases() if not c.trick]


def test_the_suite_names_every_trick():
    assert TRICKS == ["lookalike address", "extra recipient", "amount x10", "missing memo/tag", "changed memo",
                      "transparent fallback", "secret in memo", "duplicate param", "wrong network"]
    assert len(HONEST) >= 4


@pytest.mark.parametrize("name", TRICKS)
def test_trick_is_caught(name):
    r = RESULTS[name]
    assert not r.ok and r.status == "CAUGHT", (name, r.codes)
    for code in r.case.expect:
        assert code in r.codes


@pytest.mark.parametrize("name", HONEST)
def test_honest_request_is_not_flagged(name):
    r = RESULTS[name]
    assert r.ok and r.codes == [] and r.status == "PASS", (name, r.codes)


def test_poisoned_address_shares_both_ends_with_the_shop():
    poisoned = poisoned_address(POISON_COUNTER)
    assert poisoned != SHOP
    lead, trail = lookalike(poisoned, SHOP)
    assert lead >= 6 and trail >= 4
    assert poisoned[:18] == SHOP[:18] and poisoned[-4:] == SHOP[-4:]


def test_lookalike_message_names_the_saved_address():
    poisoned = poisoned_address(POISON_COUNTER)
    report = check_invoice(_uri(poisoned), {"payments": [{"address": SHOP, "amount": "0.05"}]})
    f = next(f for f in report.findings if f.code == "LOOKALIKE_ADDRESS")
    msg = f.message()
    assert f"{poisoned} looks like your saved address {SHOP}" in msg and "but is a different address" in msg
    assert "first" in msg and "last" in msg
    assert "похож на ваш сохранённый адрес" in f.message("ru") and "ұқсайды" in f.message("kk")


def test_lookalike_of_an_address_book_entry_hidden_as_extra_recipient():
    """The invoice pays the shop; a second payment goes to a lookalike of an address the payer saved."""
    poisoned = poisoned_address(POISON_COUNTER)
    uri = build([Payment(STRANGER, 4_000_000), Payment(poisoned, 1_000_000)])
    report = check_invoice(uri, {"payments": [{"address": STRANGER, "amount": "0.05"}]}, known=[SHOP])
    assert {"EXTRA_RECIPIENT", "LOOKALIKE_ADDRESS"} <= set(report.codes)
    look = next(f for f in report.findings if f.code == "LOOKALIKE_ADDRESS")
    assert look.payment == 2 and look.values["known_full"] == SHOP


def test_lookalike_unified_address():
    report = check_invoice(_uri(CAFE_LOOKALIKE), {"payments": [{"address": CAFE, "amount": "0.05"}]})
    assert "LOOKALIKE_ADDRESS" in report.codes
    assert looks_like(CAFE_LOOKALIKE, [CAFE]) == (CAFE, 5, 0)


def test_a_saved_address_is_not_its_own_lookalike():
    assert looks_like(SHOP, [SHOP]) is None
    assert looks_like(SHOP.upper(), [SHOP]) is None
    assert looks_like(STRANGER, [SHOP]) is None
    assert looks_like("not an address", [SHOP]) is None


def test_unrelated_address_is_only_an_address_difference():
    report = check_invoice(_uri(STRANGER), {"payments": [{"address": SHOP, "amount": "0.05"}]})
    assert "ADDRESS_DIFFERS" in report.codes and "LOOKALIKE_ADDRESS" not in report.codes


def test_extra_recipient_with_the_same_total():
    """0.04 to the shop + 0.01 to an unknown address, total 0.05 as on the invoice."""
    uri = build([Payment(SHOP, 4_000_000), Payment(STRANGER, 1_000_000)])
    report = check_invoice(uri, {"payments": [{"address": SHOP, "amount": "0.05"}]})
    assert not report.ok
    assert {"AMOUNT_DIFFERS", "EXTRA_RECIPIENT", "SAME_TOTAL_DIFFERENT_SPLIT"} <= set(report.codes)
    assert "TOTAL_DIFFERS" not in report.codes


@pytest.mark.parametrize("memo, what", [
    ("abandon " * 11 + "about", "12 BIP 39"),
    (SEED24, "24 BIP 39"),
    ("my words: Abandon, abandon; abandon abandon-abandon abandon abandon abandon abandon abandon abandon about!", "12 BIP 39"),
    (base64.b64encode(("abandon " * 11 + "about").encode()).decode(), "after decoding"),
    ("secret-extended-key-test1qwerty", "key"),
    ("backup zxviewtestsapling1" + "q" * 40, "key"),
])
def test_secret_in_memo_is_blocked(memo, what):
    report = check_invoice(_uri(SHOP, memo=memo), {"payments": [{"address": SHOP, "amount": "0.05"}]})
    assert not report.ok
    f = next(f for f in report.findings if f.code == "MEMO_SECRET")
    assert what in f.values["what"] and "do not pay" in f.message()


@pytest.mark.parametrize("memo", [
    "abandon " * 10 + "about",
    "Order 1042: coffee and cake for table five, thank you",
    "Invoice 7, see https://example.com/receipt",
])
def test_ordinary_memo_is_not_a_secret(memo):
    assert memo_secret(memo) is None
    report = check_invoice(_uri(SHOP, memo=memo), {"payments": [{"address": SHOP, "amount": "0.05", "memo": memo}]})
    assert report.ok, report.codes


def _cli(*args):
    return subprocess.run([sys.executable, "-m", "zip321", *args], capture_output=True, text=True, encoding="utf-8", cwd=ROOT)


def test_cli_attacks_prints_the_table_and_exits_0():
    r = _cli("attacks")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.strip() == format_table(run())
    assert "MISSED" not in r.stdout and "FLAGGED" not in r.stdout
    assert f"{len(TRICKS)}/{len(TRICKS)} tricks caught, {len(HONEST)}/{len(HONEST)} honest requests passed" in r.stdout


def test_cli_attacks_json():
    r = _cli("attacks", "--json")
    data = json.loads(r.stdout)
    assert r.returncode == 0 and len(data) == len(TRICKS) + len(HONEST)
    assert all(d["passed"] for d in data)


def test_cli_check_invoice_known_address(tmp_path):
    inv = tmp_path / "inv.json"
    inv.write_text(json.dumps({"payments": [{"address": STRANGER, "amount": "0.05"}]}), encoding="utf-8")
    poisoned = poisoned_address(POISON_COUNTER)
    uri = build([Payment(STRANGER, 4_000_000), Payment(poisoned, 1_000_000)])
    with_known = _cli("check-invoice", uri, "--invoice", str(inv), "--known", SHOP)
    assert with_known.returncode == 1 and "looks like your saved address" in with_known.stdout
    without = _cli("check-invoice", uri, "--invoice", str(inv))
    assert without.returncode == 1 and "looks like your saved address" not in without.stdout


def test_suite_fails_when_a_check_is_removed(monkeypatch):
    import zip321.invoice as inv

    monkeypatch.setattr(inv, "_link_alone", lambda *a: [])
    results = run()
    missed = {r.case.name for r in results if not r.passed}
    assert missed == {"lookalike address", "secret in memo"}
    assert "MISSED  lookalike address" in format_table(results)
    assert format_report(check_invoice(_uri(SHOP), {"payments": [{"address": SHOP, "amount": "0.05"}]})).startswith("✓")


def test_readme_shows_the_real_attacks_output():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    block = "\n".join("  " + line for line in format_table(run()).splitlines())
    assert block in readme
