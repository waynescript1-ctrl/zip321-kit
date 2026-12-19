import json
from pathlib import Path

import pytest

from zip321 import Zip321Error, decode_address
from zip321.address import encode_sapling, encode_tex, encode_transparent, encode_unified
from zip321.encoding import base58check_decode, bech32_decode, base58check_encode

DATA = Path(__file__).parent / "data"
UA_ROWS = json.loads((DATA / "unified_address.json").read_text())[2:]

T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"
TEX = "tex1s2rt77ggv6q989lr49rkgzmh5slsksa9khdgte"
TM = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"
ZTS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"


def items(row):
    d = {}
    for tc, col in ((0, 0), (1, 1), (2, 2), (3, 3)):
        if row[col]:
            d[tc] = bytes.fromhex(row[col])
    if row[4] is not None:
        d[row[4]] = bytes.fromhex(row[5])
    return d


@pytest.mark.parametrize("row", UA_ROWS, ids=lambda r: r[6][:14])
def test_official_unified_address_vectors(row):
    info = decode_address(row[6])
    assert info.kind == "unified" and info.network == "main" and info.revision == 0
    expected = [n for c, n in ((0, "p2pkh"), (1, "p2sh"), (2, "sapling"), (3, "orchard")) if row[c]]
    assert [r for r in info.receivers if not r.startswith("unknown")] == expected
    assert info.has_orchard == bool(row[3])
    assert info.can_receive_memo
    if row[4] is not None:
        assert f"unknown-0x{row[4]:X}" in info.receivers
    assert encode_unified("u", items(row)) == row[6]


def test_tex_and_t1_share_the_key_hash():
    assert decode_address(TEX).kind == "tex"
    assert bech32_decode(TEX)[1] == base58check_decode(T1)[2:]
    assert encode_tex("main", base58check_decode(T1)[2:]) == TEX


@pytest.mark.parametrize(
    "addr,kind,net,memo",
    [(T1, "p2pkh", "main", False), (TM, "p2pkh", "test", False), (ZTS, "sapling", "test", True), (TEX, "tex", "main", False)],
)
def test_known_addresses(addr, kind, net, memo):
    info = decode_address(addr)
    assert (info.kind, info.network, info.can_receive_memo) == (kind, net, memo)


def test_all_transparent_prefixes():
    h = bytes(range(20))
    for kind, net, start in (("p2pkh", "main", "t1"), ("p2sh", "main", "t3"), ("p2pkh", "test", "tm"), ("p2sh", "test", "t2")):
        a = encode_transparent(kind, net, h)
        assert a.startswith(start)
        info = decode_address(a)
        assert (info.kind, info.network) == (kind, net)


def test_sapling_networks():
    raw = bytes(range(43))
    for net, start in (("main", "zs1"), ("test", "ztestsapling1"), ("regtest", "zregtestsapling1")):
        a = encode_sapling(net, raw)
        assert a.startswith(start) and decode_address(a).network == net
        assert decode_address(a.upper()).kind == "sapling"


def test_sprout_rejected():
    for prefix in (bytes([0x16, 0x9A]), bytes([0x16, 0xB6])):
        with pytest.raises(Zip321Error) as e:
            decode_address(base58check_encode(prefix + bytes(64)))
        assert e.value.code == "SPROUT_NOT_ALLOWED"


def test_unified_rules():
    sap, orc, pkh = bytes(43), bytes(range(43)), bytes(20)
    ok = decode_address(encode_unified("utest", {2: sap, 3: orc}))
    assert ok.network == "test" and ok.has_orchard
    for hrp, its in (
        ("u", {0: pkh}),  # rev 0 needs shielded
        ("u", {0: pkh, 1: pkh, 2: sap}),  # p2pkh + p2sh
        ("zu", {0: pkh, 3: orc}),  # zu has no transparent
        ("u", {2: bytes(42)}),  # wrong length
        ("u", {2: sap, 0xE0: bytes(4)}),  # rev 0 MUST-understand
        ("tu", {2: sap, 0xE5: bytes(4)}),  # unknown MUST-understand
        ("u", {0xC5: bytes(30)}),  # metadata only
    ):
        with pytest.raises(Zip321Error) as e:
            decode_address(encode_unified(hrp, its))
        assert e.value.code == "INVALID_ADDRESS", (hrp, its)
    tu = decode_address(encode_unified("tu", {0: pkh, 0xE0: (1000).to_bytes(4, "little")}))
    assert tu.revision == 2 and not tu.can_receive_memo and tu.metadata == {"expiry_height": 1000}
    unk = decode_address(encode_unified("u", {2: sap, 0x30: b"xyz", 0xC5: b"m"}))
    assert unk.receivers == ("sapling", "unknown-0x30")


@pytest.mark.parametrize("addr,code", [("", "EMPTY_ADDRESS"), ("t1-x", "ADDRESS_SYNTAX"), ("hello", "INVALID_ADDRESS"),
                                       ("zs1abc", "INVALID_ADDRESS"), (T1[:-1] + "x", "INVALID_ADDRESS")])
def test_bad_addresses(addr, code):
    with pytest.raises(Zip321Error) as e:
        decode_address(addr)
    assert e.value.code == code
