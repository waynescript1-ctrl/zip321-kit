"""The link paid in a mobile wallet (docs/LIVE_PAYMENT.md, docs/live/path-live.json) is what `zip321 make` builds."""

import json
from pathlib import Path

from zip321 import parse
from zip321.cli import main

ROOT = Path(__file__).resolve().parents[1]
REC = json.loads((ROOT / "docs" / "live" / "path-live.json").read_text(encoding="utf-8"))


def test_make_rebuilds_the_paid_link_byte_for_byte(capsys, tmp_path):
    m = REC["make"]
    argv = ["make", "--to", m["to"], "--amount", m["amount"], "--memo", m["memo"], "--label", m["label"],
            "--network", m["network"], "--svg", str(tmp_path / "qr.svg")]
    assert main(argv) == 0
    assert capsys.readouterr().out.splitlines()[-1] == REC["uri"]


def test_the_paid_link_asks_for_what_the_transaction_carried():
    p = parse(REC["uri"], network="test").payments[0]
    assert p.amount_zat == REC["amount_zat"] == 200000
    assert p.memo.decode() == REC["make"]["memo"]
    assert len(REC["txid"]) == 64 and REC["block"] == 4763020
