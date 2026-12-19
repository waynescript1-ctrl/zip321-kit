"""A missing or extra zero (0.012 instead of 0.0012) is reported as AMOUNT_DECIMAL_SHIFT, the same way in Python and JS."""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from zip321.invoice import NOTE_CODES, check_invoice, decimal_shift
from zip321.uri import format_amount

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
TM = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"
TB = "tmASEZrd5JevqDoq4S6zxoetJ76ovMJLvme"
MAX_ZAT = 21_000_000 * 10**8


def codes(link_amount: str, invoice_amount: str) -> list[str]:
    return check_invoice(f"zcash:{TM}?amount={link_amount}", {"network": "test", "payments": [{"address": TM, "amount": invoice_amount}]}).codes


def test_missing_zero_example():
    r = check_invoice(f"zcash:{TM}?amount=0.012", {"network": "test", "payments": [{"address": TM, "amount": "0.0012"}]})
    assert r.codes == ["AMOUNT_DIFFERS", "AMOUNT_DECIMAL_SHIFT", "TOTAL_DIFFERS"] and not r.ok
    f = r.findings[1]
    assert f.values == {"exp": "0.0012", "got": "0.012", "factor": "10", "dir": "more"}
    assert f.message("en") == "Line 1: looks like a misplaced decimal point: 0.012 ZEC instead of 0.0012 ZEC, 10× more. Count the zeros before paying."
    assert "в 10 раз больше" in f.message("ru") and "10 есе көп" in f.message("kk")
    assert "AMOUNT_DECIMAL_SHIFT" in NOTE_CODES


@pytest.mark.parametrize("k", range(1, 9))
@pytest.mark.parametrize("direction", ["more", "less"])
def test_every_shift_factor(k, direction):
    exp = 12_345 if direction == "more" else 12_345 * 10**k
    got = exp * 10**k if direction == "more" else 12_345
    assert decimal_shift(exp, got) == (10**k, direction)
    r = check_invoice(f"zcash:{TM}?amount={format_amount(got)}", {"network": "test", "payments": [{"address": TM, "amount": format_amount(exp)}]})
    shift = [f for f in r.findings if f.code == "AMOUNT_DECIMAL_SHIFT"]
    assert len(shift) == 1 and shift[0].values["factor"] == str(10**k) and shift[0].values["dir"] == direction
    word = {"more": ("more", "больше", "көп"), "less": ("less", "меньше", "аз")}[direction]
    assert [word[i] in shift[0].message(lang) for i, lang in enumerate(("en", "ru", "kk"))] == [True] * 3


def test_equal_amounts_are_not_a_shift():
    assert codes("0.0012", "0.0012") == ["ALL_MATCH", "MATCH"]
    assert decimal_shift(120_000, 120_000) is None


@pytest.mark.parametrize("link,invoice", [("0.0024", "0.0012"), ("0.0006", "0.0012"), ("0.0013", "0.0012"), ("0.12", "0.0013"), ("0", "0.1"), ("5", "0.5000001")])
def test_other_differences_stay_generic(link, invoice):
    assert codes(link, invoice) == ["AMOUNT_DIFFERS", "TOTAL_DIFFERS"]


def test_shift_on_one_line_of_many():
    inv = {"network": "test", "payments": [{"address": TM, "amount": "1"}, {"address": TB, "amount": "0.05"}]}
    r = check_invoice(f"zcash:?address={TM}&amount=1&address.1={TB}&amount.1=0.5", inv)
    assert r.codes == ["MATCH", "AMOUNT_DIFFERS", "AMOUNT_DECIMAL_SHIFT", "TOTAL_DIFFERS"]
    assert r.findings[2].line == 2 and r.findings[2].payment == 2


def _pairs() -> list[tuple[int, int]]:
    rnd = random.Random(321)
    out = []
    for _ in range(400):
        exp = rnd.choice([rnd.randint(1, 10**8), rnd.randint(1, 999) * 10 ** rnd.randint(0, 9)])
        kind = rnd.randrange(4)
        if kind == 0:
            got = exp * 10 ** rnd.randint(1, 8)
        elif kind == 1:
            k = rnd.randint(1, 8)
            exp, got = exp * 10**k, exp
        elif kind == 2:
            got = exp
        else:
            got = exp * rnd.choice([2, 3, 5, 11, 20, 25, 50, 99, 101]) + rnd.choice([0, 0, 1])
        if exp <= MAX_ZAT and got <= MAX_ZAT:
            out.append((exp, got))
    return out


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_js_equals_python_on_generated_pairs():
    pairs = _pairs()
    assert sum(decimal_shift(e, g) is not None for e, g in pairs) > 100 and sum(decimal_shift(e, g) is None for e, g in pairs) > 100
    cases = [{"uri": f"zcash:{TM}?amount={format_amount(g)}", "invoice": {"network": "test", "payments": [{"address": TM, "amount": format_amount(e)}]}} for e, g in pairs]
    script = r"""
const INV = require('./web/invoice.js');
const { INVOICE, ERRORS } = require('./web/i18n.js');
const vs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(vs.map(v => {
  const r = INV.checkInvoice(v.uri, v.invoice);
  return { codes: r.findings.map(f => f.code), values: r.findings.map(f => f.values),
           messages: ['en', 'ru', 'kk'].map(l => r.findings.map(f => INV.render(f, l, INVOICE, ERRORS))) };
})));
"""
    r = subprocess.run([NODE, "-e", script], input=json.dumps(cases).encode(), capture_output=True, cwd=ROOT, timeout=300)
    assert r.returncode == 0, r.stderr.decode()
    for c, js in zip(cases, json.loads(r.stdout)):
        py = check_invoice(c["uri"], c["invoice"])
        assert js["codes"] == py.codes, c["uri"]
        assert js["values"] == [f.values for f in py.findings], c["uri"]
        assert js["messages"] == [[f.message(lang) for f in py.findings] for lang in ("en", "ru", "kk")], c["uri"]
