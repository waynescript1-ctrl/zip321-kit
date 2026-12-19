"""What the parser does with addresses around the NU6.3 (Ironwood) and later upgrades (docs/NETWORK_UPGRADES.md).

Ironwood adds no address encoding and no Unified Address typecode: after NU6.3 a payment to the Orchard receiver
of an existing UA is sent through the Ironwood pool (ZIP 326, "Restrictions on sending"); ZIP 316's typecode table
still ends at 0x03 Orchard, 0x04..=0xBF unassigned. So the questions for a ZIP 321 parser are: do today's
Orchard-receiver links still parse (yes, unchanged), and what happens to a receiver type it does not know yet.
"""

import pytest

from zip321 import Zip321Error, parse
from zip321.address import decode_address, encode_sapling, encode_unified

ORCH, SAP, PKH = bytes(range(43)), bytes(43), bytes(20)
FUTURE = 0x04  # first unassigned receiver typecode in ZIP 316


def _code(uri, **kw):
    with pytest.raises(Zip321Error) as e:
        parse(uri, **kw)
    return e.value.code


def test_orchard_receiver_links_parse_unchanged():
    # the receivers Ironwood payments go to are the existing Orchard receivers
    for hrp, net in (("u", "main"), ("utest", "test"), ("zu", "main"), ("zutest", "test")):
        ua = encode_unified(hrp, {0x03: ORCH})
        req = parse(f"zcash:{ua}?amount=1&memo=SGk", network=net)
        info = req.payments[0].info
        assert info.has_orchard and info.can_receive_memo and req.payments[0].amount_zat == 100_000_000


def test_future_receiver_next_to_orchard_is_ignored_as_zip316_requires():
    ua = encode_unified("u", {0x02: SAP, 0x03: ORCH, FUTURE: b"\x01" * 43})
    info = decode_address(ua)
    assert info.receivers == ("sapling", "orchard", "unknown-0x4")
    assert parse(f"zcash:{ua}?amount=1&memo=SGk").payments[0].info.can_receive_memo


def test_revision0_ua_with_only_a_future_receiver_is_refused():
    # ZIP 316: a Revision 0 UA "MUST contain at least one shielded Item (currently Typecodes 0x02 and 0x03)"
    assert _code(f"zcash:{encode_unified('u', {FUTURE: bytes(43)})}?amount=1") == "INVALID_ADDRESS"


def test_revision2_ua_with_only_a_future_receiver_is_accepted_but_takes_no_memo():
    # Revision 2 drops the shielded-item rule: the link parses, though no receiver in it is one a wallet
    # of today can pay. The parser does not know whether the new type carries memos, so a memo is refused.
    ua = encode_unified("zu", {FUTURE: bytes(43)})
    info = parse(f"zcash:{ua}?amount=1").payments[0].info
    assert info.receivers == ("unknown-0x4",) and not info.has_orchard
    assert _code(f"zcash:{ua}?amount=1&memo=SGk") == "MEMO_ON_TRANSPARENT"


def test_custom_asset_still_needs_an_orchard_receiver():
    asset = "AEcnAAAAAAAAAADerb7v3q2-796tvu_erb7v3q2-796tvu_erb7v3q2-7xEiM0RVZneImQCqu8zd7v8AESIzRFVmd4iZqrvM3e7_"
    future_only = encode_unified("zu", {FUTURE: bytes(43)})
    assert _code(f"zcash:{future_only}?req-asset={asset}") == "ASSET_REQUIRES_ORCHARD"
    parse(f"zcash:{encode_unified('u', {0x03: ORCH})}?req-asset={asset}")


def test_sapling_only_recipient_still_parses():
    # ZIP 219 (Draft, NU8) would let Sapling outputs be funded only by Sapling spends. A link cannot say which
    # pool pays it, so the parser keeps accepting Sapling recipients; it does not warn (docs/NETWORK_UPGRADES.md).
    zs = encode_sapling("main", SAP)
    assert parse(f"zcash:{zs}?amount=1").payments[0].info.kind == "sapling"
    assert decode_address(encode_unified("u", {0x02: SAP})).receivers == ("sapling",)
