"""docs/CI.md: the commands it shows pass on the example files and fail on a changed amount."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "CI.md").read_text(encoding="utf-8")
LINK_FILE = ROOT / "docs" / "ci-example" / "checkout-link.txt"
INVOICE = ROOT / "docs" / "invoice-example.json"
QR = ROOT / "docs" / "ci-example" / "checkout-qr.png"


def zip321(*args):
    return subprocess.run([sys.executable, "-m", "zip321", *args], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8")


def test_doc_shows_the_commands_this_test_runs():
    shell = DOC.split("```sh", 1)[1].split("```", 1)[0]
    assert 'python -m zip321 check-invoice "$LINK" --invoice docs/invoice-example.json' in shell
    assert 'python -m zip321 qr "$LINK" --png expected-qr.png' in shell
    assert "cmp expected-qr.png docs/ci-example/checkout-qr.png" in shell
    workflow = DOC.split("```yaml", 1)[1].split("```", 1)[0]
    for line in shell.strip().splitlines():
        assert line.strip() in workflow
    assert re.search(r"entry: sh -c 'python -m zip321 check-invoice .*--invoice docs/invoice-example.json'", DOC)


def test_example_link_matches_invoice_and_qr(tmp_path):
    link = LINK_FILE.read_text(encoding="utf-8").strip()
    r = zip321("check-invoice", link, "--invoice", str(INVOICE))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "MATCHES the invoice" in r.stdout
    out = tmp_path / "expected-qr.png"
    assert zip321("qr", link, "--png", str(out)).returncode == 0
    assert out.read_bytes() == QR.read_bytes()


def test_changed_amount_fails_the_build(tmp_path):
    link = LINK_FILE.read_text(encoding="utf-8").strip().replace("amount=1&", "amount=10&")
    r = zip321("check-invoice", link, "--invoice", str(INVOICE))
    assert r.returncode == 1
    assert "the link asks 10 ZEC" in r.stdout
    assert "the link asks 10 ZEC" in DOC
    out = tmp_path / "expected-qr.png"
    zip321("qr", link, "--png", str(out))
    assert out.read_bytes() != QR.read_bytes()  # a QR swapped for another amount is caught by cmp
