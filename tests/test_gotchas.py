"""docs/GOTCHAS.md names vector ids; they must exist. Plus the live testnet link (Orchard-only address)."""

import json
import re
from pathlib import Path

from zip321 import conformance, parse
from zip321.address import decode_address

ROOT = Path(__file__).resolve().parents[1]
LIVE_LINK = (
    "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa"
    "?amount=0.001&memo=emlwMzIxLWtpdCBsaXZlIHRlc3QgMjAyNi0xMi0xOTogdGhpcyBsaW5rIHdhcyBidWlsdCBieSBweXRob24gLW0gemlwMzIxIG1ha2U"
)


INVOICE_IDS = {v["id"] for v in json.loads((ROOT / "zip321" / "vectors" / "invoice-vectors.json").read_text(encoding="utf-8"))["vectors"]}


def test_gotcha_vector_ids_exist():
    ids = {v["id"] for v in conformance.load_vectors()["vectors"]} | INVOICE_IDS
    text = (ROOT / "docs" / "GOTCHAS.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`((?:zip|memo|addr|amount|network)-[A-Za-z0-9,.\-_]+)`", text))
    assert named, "no vector ids found in GOTCHAS.md"
    assert named <= ids, sorted(named - ids)


def test_gotcha_swapped_qr_row_names_invoice_vectors():
    text = (ROOT / "docs" / "GOTCHAS.md").read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| Swapped QR"))
    named = set(re.findall(r"`([a-z0-9-]+)`", row)) & INVOICE_IDS
    assert {"extra-recipient-same-total", "amount-moved-between-recipients", "ua-with-attacker-orchard"} <= named


def test_orchard_only_live_link_carries_memo():
    req = parse(LIVE_LINK, network="test")
    p = req.payments[0]
    assert p.amount_zat == 100_000
    assert p.memo.startswith(b"zip321-kit live test")
    info = decode_address(p.address)
    assert info.network == "test" and info.can_receive_memo
    assert list(info.receivers) == ["orchard"]
