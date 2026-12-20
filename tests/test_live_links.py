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


def test_every_txid_in_the_docs_links_to_a_block_explorer():
    import re

    root = Path(__file__).resolve().parents[1]
    full = {"37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019",
            "9f76e7ed02d46e7eb6901926d2b4aaf52960d4c2c45a2acec072cfa5bce23817",
            "91132231df275e12088b81ac406b4391cb3d42567185a3b602a2454b125c93ff",
            "4677ae4c0742176cd2d75ac8eea28f8af516d003139a6c215bb0ecb9cfab0b2a",
            "1aca7bf3ca5cd67c44e5b1812caa5db7128714680b03b08b6c0f162da0267518",
            "39e73c6f7a520c3aab876b8a9c4c484bd01f3e9cf923e68cf4909028b1e69421",
            "9be9a2a6ce1ab72963431483e20614e8dc9b0de61bdb4f4063c31b813a908866",
            "76c5f488b9dc46551ae79f19439c43eecf5a6797c6df8e1bdaf89385b7c00801",
            "05c4a72385876e394e01299192fea0187b87d5569daf72d00a7074b57fc12f63"}
    for name in ("README.md", "docs/LIVE_PAYMENT.md", "docs/DEVTOOL.md", "docs/TXCHECK.md", "docs/REFUND.md"):
        text = (root / name).read_text(encoding="utf-8")
        for short in re.findall(r"`([0-9a-f]{8})…([0-9a-f]{4})`", text):
            txid = next(t for t in full if t.startswith(short[0]) and t.endswith(short[1]))
            assert f"`{short[0]}…{short[1]}`](https://testnet.cipherscan.app/tx/{txid})" in text, (name, short)
        for txid in full:
            if txid in text:
                assert f"https://testnet.cipherscan.app/tx/{txid}" in text, (name, txid)
