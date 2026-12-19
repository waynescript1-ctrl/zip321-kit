"""Link vs. invoice comparison (zip321/invoice.py, python -m zip321 check-invoice)."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from zip321 import InvoiceError, check_invoice, load_invoice
from zip321.cli import main
from zip321.invoice import address_identity, invoice_messages, shared_receivers

ROOT = Path(__file__).resolve().parents[1]
VECTORS = json.loads((ROOT / "zip321" / "vectors" / "invoice-vectors.json").read_text(encoding="utf-8"))["vectors"]
BY_ID = {v["id"]: v for v in VECTORS}
TM = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"
ZS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"


def test_enough_vectors_and_unique_ids():
    assert len(VECTORS) >= 15
    assert len(BY_ID) == len(VECTORS)


@pytest.mark.parametrize("v", VECTORS, ids=[v["id"] for v in VECTORS])
def test_vector(v):
    report = check_invoice(v["uri"], v["invoice"])
    assert report.codes == v["expect"]
    assert report.ok is v["ok"]


def test_vectors_file_is_up_to_date():
    r = subprocess.run([sys.executable, "tools/make_invoice_vectors.py", "--check"], cwd=ROOT)
    assert r.returncode == 0, "run python tools/make_invoice_vectors.py"


def test_extra_recipient_rows_and_messages():
    report = check_invoice(BY_ID["extra-recipient-same-total"]["uri"], BY_ID["extra-recipient-same-total"]["invoice"])
    assert [r.status for r in report.rows] == ["differs", "extra"]
    assert report.rows[1].actual_amount == "0.1"
    text = [f.message("en") for f in report.findings]
    assert text[0].startswith("Line 1: the invoice asks 1 ZEC")
    assert "not on the invoice: 0.1 ZEC" in text[1]
    assert "total alone" in text[2]


def test_shares_receiver_names_the_receiver():
    v = BY_ID["ua-with-attacker-orchard"]
    f = check_invoice(v["uri"], v["invoice"]).findings[1]
    assert f.code == "SHARES_RECEIVER" and f.values["recv"] == "sapling"
    assert "byte-for-byte" in f.message("en") and "байт в байт" in f.message("ru")


def test_address_equality_is_byte_equality():
    assert address_identity(ZS) == address_identity(ZS.upper())
    assert address_identity(ZS) != address_identity(TM)
    assert shared_receivers(ZS, ZS.upper()) == ["sapling"]
    assert shared_receivers(ZS, TM) == []


def test_link_invalid_keeps_the_parser_error():
    v = BY_ID["percent-trap-amount"]
    f = check_invoice(v["uri"], v["invoice"]).findings[0]
    assert f.values == {"error": "PERCENT_NOT_ALLOWED", "param": "amount"}
    assert "%" in f.message("kk")


@pytest.mark.parametrize(
    "invoice, needle",
    [
        ("not json", "not valid JSON"),
        ({"payments": []}, "non-empty"),
        ([{"address": TM, "amount": 1}], "string"),
        ([{"address": TM, "amount": "1,5"}], "amount"),
        ([{"address": TM + "x"}], "INVALID_ADDRESS"),
        ({"network": "main", "payments": [{"address": TM}]}, "the invoice says main"),
        ([{"address": TM}, {"address": "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"}], "mixes networks"),
        ([{"address": ZS, "memo": "a", "memo_hex": "61"}], "not both"),
        ([{"address": TM, "amout": "1"}], "unknown field"),
        ([{"address": ZS, "memo": "x" * 513}], "512"),
    ],
)
def test_bad_invoices_are_refused(invoice, needle):
    with pytest.raises(InvoiceError, match=re.escape(needle)):
        load_invoice(invoice)


def test_invoice_accepts_list_memo_hex_and_bom(tmp_path):
    f = tmp_path / "inv.json"
    f.write_text("\ufeff" + json.dumps([{"address": ZS, "amount": "0.1", "memo_hex": "4869"}]), encoding="utf-8")
    lines = load_invoice(f)
    assert lines[0].memo == b"Hi" and lines[0].amount_zat == 10_000_000
    assert check_invoice(f"zcash:{ZS}?amount=0.1&memo=SGk", lines).ok


def test_messages_complete_with_same_placeholders():
    msgs = invoice_messages()
    for code, tr in msgs.items():
        assert set(tr) == {"en", "ru", "kk"}, code
        holes = {lang: set(re.findall(r"\{(\w+)\}", s)) for lang, s in tr.items()}
        assert holes["ru"] == holes["en"] == holes["kk"], code


def test_every_code_in_vectors_has_a_message():
    used = {c for v in VECTORS for c in v["expect"]}
    assert used <= set(invoice_messages())


def _write(tmp_path, v):
    f = tmp_path / "invoice.json"
    f.write_text(json.dumps(v["invoice"]), encoding="utf-8")
    return str(f)


def test_cli_exit_codes(tmp_path, capsys):
    good = BY_ID["match-single"]
    assert main(["check-invoice", good["uri"], "--invoice", _write(tmp_path, good)]) == 0
    assert "MATCHES the invoice" in capsys.readouterr().out
    bad = BY_ID["extra-recipient-same-total"]
    assert main(["check-invoice", bad["uri"], "--invoice", _write(tmp_path, bad), "--lang", "ru"]) == 1
    out = capsys.readouterr().out
    assert "НЕ СОВПАДАЕТ" in out and "Ссылка добавляет получателя" in out
    broken = tmp_path / "broken.json"
    broken.write_text('{"payments": [{"address": "tm1", "amount": 1}]}', encoding="utf-8")
    assert main(["check-invoice", good["uri"], "--invoice", str(broken)]) == 2
    assert "invoice error" in capsys.readouterr().err


def test_cli_json(tmp_path, capsys):
    v = BY_ID["amount-moved-between-recipients"]
    assert main(["check-invoice", v["uri"], "--invoice", _write(tmp_path, v), "--json", "--lang", "kk"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False
    assert [f["code"] for f in data["findings"]] == v["expect"]
    assert data["findings"][0]["message"].startswith("1-жол")


def test_cli_subprocess_module_entry(tmp_path):
    v = BY_ID["ua-with-attacker-orchard"]
    r = subprocess.run(
        [sys.executable, "-m", "zip321", "check-invoice", v["uri"], "--invoice", _write(tmp_path, v)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    )
    assert r.returncode == 1 and "share a sapling receiver" in r.stdout
