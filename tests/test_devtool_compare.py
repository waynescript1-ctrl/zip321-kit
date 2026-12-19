"""tools/devtool_compare.py: parsing of `zcash-devtool inspect` output (no binary needed)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("devtool_compare", ROOT / "tools" / "devtool_compare.py")
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)

SAPLING = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"
T1 = "t1PMfbhKMwSpMcAwFvAQo3ZXPcGs3drTqbe"


def test_two_payments_with_memo_label_message():
    out = (
        "ZIP 321 payment request\n"
        " - Payment count: 2\n"
        " - Total: 112345600 zatoshis (1.123456 ZEC)\n"
        "\n"
        " Payment #0:\n"
        f"   - Address: {T1}\n"
        "   - Amount: 12345600 zatoshis (0.123456 ZEC)\n"
        "   - Label: apple banana\n"
        "\n"
        " Payment #1:\n"
        f"   - Address: {SAPLING}\n"
        "   - Amount: 100000000 zatoshis (1 ZEC)\n"
        "   - Memo: 'This is a unicode memo ✨🦄🏆🎉'\n"
        "   - Message: Thank you\n"
    )
    got = dc.parse_inspect(out, 0)
    assert got["ok"] is True
    p0, p1 = got["payments"]
    assert p0 == {"index": 0, "address": T1, "amount_zat": "12345600", "memo_hex": None,
                  "label": "apple banana", "message": None}
    assert p1["index"] == 1 and p1["address"] == SAPLING and p1["amount_zat"] == "100000000"
    assert p1["memo_hex"] == "This is a unicode memo ✨🦄🏆🎉".encode().hex()
    assert p1["message"] == "Thank you" and p1["label"] is None


def test_amount_not_specified_and_other_params_ignored():
    out = (
        "ZIP 321 payment request\n - Payment count: 1\n"
        "One or more payments does not include a value; cannot compute total.\n\n"
        f" Payment #0:\n   - Address: {T1}\n   - Amount: not specified\n   - foo: bar\n"
    )
    p = dc.parse_inspect(out, 0)["payments"][0]
    assert p["amount_zat"] is None and p["address"] == T1


def test_value_with_newline_is_kept():
    out = f"ZIP 321 payment request\n\n Payment #0:\n   - Address: {T1}\n   - Message: line one\nline two\n"
    assert dc.parse_inspect(out, 0)["payments"][0]["message"] == "line one\nline two"


def test_rejection_and_other_formats():
    got = dc.parse_inspect("String does not match known Zcash data formats.\n", 2)
    assert got["ok"] is False and got["error"] == "NOT_ZIP321"
    other = dc.parse_inspect("Address\n - Network: main\n - Kind: p2pkh\n", 0)
    assert other == {"ok": False, "error": "OTHER_FORMAT", "detail": "Address"}


def test_zero_payments():
    got = dc.parse_inspect("ZIP 321 payment request\n - Payment count: 0\n - Total: 0 zatoshis (0 ZEC)\n", 0)
    assert got == {"ok": True, "payments": []}


def test_memo_renderings():
    assert dc.memo_hex("empty") == "f6"
    assert dc.memo_hex("''") == ""
    assert dc.memo_hex("'hi'") == "6869"
    assert dc.memo_hex("Memo::Arbitrary(01:02:00:00)") == "ff0102"
    # devtool prints only the first byte of a "future" memo: not recoverable
    assert dc.memo_hex("Memo::Future(fb)") is None
    assert dc.memo_first_byte("Memo::Future(fb)") == "fb"
    assert dc.memo_first_byte("'hi'") == "68"
    assert dc.memo_hex("invalid memo: invalid utf-8 sequence") is None


def test_future_memo_is_recorded_not_compared():
    out = f"ZIP 321 payment request\n\n Payment #0:\n   - Address: {T1}\n   - Memo: Memo::Future(f6)\n"
    p = dc.parse_inspect(out, 0)["payments"][0]
    assert "memo_hex" not in p and p["memo_first_byte"] == "f6"


def test_skips_cleanly_without_binary(monkeypatch, capsys):
    monkeypatch.setattr(dc, "find_devtool", lambda explicit: None)
    assert dc.main([]) == 0
    assert "skipping" in capsys.readouterr().out
