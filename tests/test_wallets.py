"""zip321/wallets.py: wallet behavior notes in lint, guard and privacy, and the table in docs/WALLET_BEHAVIOR.md."""

import json
from pathlib import Path

import pytest

from zip321.cli import main
from zip321.lint import format_report, lint
from zip321.scan import explain_link
from zip321.uri import parse
from zip321.wallets import ATTRIBUTION, CODES, SOURCE, TEXTS, WALLETS, memo_issue, wallet_notes

ROOT = Path(__file__).resolve().parents[1]
ZS = "zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn"
T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"
MULTI = f"zcash:{ZS}?amount=1&address.1={T1}&amount.1=2"


def codes(uri):
    return [n.code for n in wallet_notes(parse(uri), uri)]


def test_table_rows_carry_evidence_and_source():
    assert SOURCE == "https://appliedzcash.com/patterns/batch-payouts/reference/"
    assert "tested Nov 2026 per appliedzcash.com" in ATTRIBUTION
    assert set(TEXTS) == set(CODES)
    for r in WALLETS:
        assert r["evidence"] in ("tested", "source-only") and r["source"] == SOURCE
    tested = {(r["wallet"], r["version"]) for r in WALLETS if r["evidence"] == "tested"}
    assert tested == {("Zkool", "6.35.0"), ("Zingo PC", "2.0.29"), ("Zingo mobile", "2.1.1"), ("Vizor", "0.0.65")}
    hidden = [r for r in WALLETS if r["behavior"] == "hidden_payment"]
    assert [(r["wallet"], r["version"]) for r in hidden] == [("Zodl Android", "3.19.0-3.21.2")]


def test_docs_table_matches_the_code():
    doc = (ROOT / "docs" / "WALLET_BEHAVIOR.md").read_text(encoding="utf-8")
    assert SOURCE in doc and "CC0" in doc
    for r in WALLETS:
        assert f"| {r['wallet']} | {r['version']} | {r['evidence']} | {r['behavior']} |" in doc, r


def test_single_payment_with_path_address_and_ascii_memo_has_no_notes():
    assert codes(f"zcash:{ZS}?amount=1&memo=T3JkZXIgNDI") == []


def test_multi_payment_notes():
    assert codes(MULTI) == ["WALLET_HIDDEN_PAYMENT", "WALLET_MULTI_PAYMENT"]
    notes = wallet_notes(parse(MULTI), MULTI)
    assert "signs and sends all 2 payments (total 3 ZEC)" in notes[0].detail
    multi = notes[1].detail
    assert "payment 1 only: Zingo mobile 2.1.1 (tested)" in multi and "Vizor 0.0.65 (tested)" in multi
    assert "refused:" in multi and "Zodl Android 3.22.0" in multi and "Edge 4.53.1" in multi
    assert "empty recipient: Unstoppable" in multi and "accepted: Zkool 6.35.0 (tested), Zingo PC 2.0.29 (tested)" in multi


def test_address_only_as_parameter():
    one = f"zcash:?address={ZS}&amount=1"
    assert codes(one) == ["WALLET_ADDRESS_PARAM"]
    d = wallet_notes(parse(one), one)[0].detail
    assert "Unstoppable" in d and "Zipher" in d and "refuse: Edge 4.53.1" in d and "right after 'zcash:'" in d
    two = f"zcash:?address={ZS}&amount=1&address.1={T1}&amount.1=2"
    assert codes(two) == ["WALLET_HIDDEN_PAYMENT", "WALLET_MULTI_PAYMENT", "WALLET_ADDRESS_PARAM"]
    assert "payment 0's address" in wallet_notes(parse(two), two)[2].detail


@pytest.mark.parametrize("memo, why", [
    (b"Order 42", None),
    (b"~ !", None),
    (b"line 1\nline 2", "more than one line"),
    (b"tab\there", "control characters"),
    ("Заказ".encode(), "non-ASCII characters"),
    (b"\xf6\x00", "binary (not UTF-8)"),
    (b"\x7f", "control characters"),
])
def test_memo_issue(memo, why):
    assert memo_issue(memo) == why


def test_memo_note_names_the_parameter():
    uri = f"zcash:?address={ZS}&amount=1&address.1={ZS}&amount.1=1&memo.1=0JfQsNC60LDQtw"
    notes = [n for n in wallet_notes(parse(uri), uri) if n.code == "WALLET_MEMO_BYTES"]
    assert [n.param for n in notes] == ["memo.1"] and "non-ASCII" in notes[0].detail


def test_lint_reports_wallet_notes_apart_from_zip_warnings():
    r = lint(MULTI)
    assert r.ok and [w.code for w in r.wallet] == ["WALLET_HIDDEN_PAYMENT", "WALLET_MULTI_PAYMENT"]
    assert all(not c.startswith("WALLET_") for c, _, _ in r.warnings)  # ZIP warnings unchanged (JS parity)
    j = r.to_json()
    assert j["wallet_notes"][0]["source"] == SOURCE and "tested Nov 2026" in j["wallet_notes"][0]["attribution"]
    text = format_report(r)
    assert "wallet: WALLET_HIDDEN_PAYMENT" in text and "appliedzcash.com" in text
    assert lint(f"zcash:{ZS}?amount=1").to_json()["wallet_notes"] == []
    assert lint("zcash:?amount=1").wallet == []  # an invalid link has no notes


def test_cli_lint_json_has_wallet_notes(capsys):
    main(["lint", MULTI, "--json"])
    j = json.loads(capsys.readouterr().out)
    assert [w["code"] for w in j["wallet_notes"]] == ["WALLET_HIDDEN_PAYMENT", "WALLET_MULTI_PAYMENT"]


def test_privacy_explanation_mentions_wallet_behavior():
    text = "\n".join(explain_link(MULTI))
    assert "Wallet behavior (WALLET_HIDDEN_PAYMENT)" in text and SOURCE in text
    assert "Wallet behavior" not in "\n".join(explain_link(f"zcash:{ZS}?amount=1"))
