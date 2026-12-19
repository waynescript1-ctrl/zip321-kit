import random

import pytest

from zip321 import CODES, EXPLAIN, Payment, Zip321Error, build, format_amount, parse, parse_amount, validate
from zip321.uri import Asset, pct_encode

T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"
ZTS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"
TM = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"


def code(uri, **kw):
    e = validate(uri, **kw)
    return e and e.code


def test_every_code_has_explanation():
    assert CODES == set(EXPLAIN) and all(EXPLAIN.values())


def test_parse_zip_example_fields():
    r = parse(f"zcash:{ZTS}?amount=1&memo=VGhpcyBpcyBhIHNpbXBsZSBtZW1vLg&message=Thank%20you%20for%20your%20purchase")
    (p,) = r.payments
    assert p.amount_zat == 100_000_000 and p.amount_zec == "1"
    assert p.memo == b"This is a simple memo."
    assert p.message == "Thank you for your purchase"
    assert p.info.kind == "sapling" and r.network == "test"


@pytest.mark.parametrize(
    "s,zat",
    [("0", 0), ("1", 10**8), ("0.1", 10**7), ("00.500", 5 * 10**7), ("21000000", 21 * 10**14), ("0.00000001", 1), ("123.456", 12345600000)],
)
def test_amounts(s, zat):
    assert parse_amount(s) == zat


@pytest.mark.parametrize("zat", [0, 1, 10, 10**8, 123456789, 21 * 10**14, 5 * 10**7])
def test_format_amount_roundtrip(zat):
    assert parse_amount(format_amount(zat)) == zat


def test_format_amount_minimal():
    assert format_amount(150_000_000) == "1.5"
    assert format_amount(10**8) == "1"
    with pytest.raises(Zip321Error):
        format_amount(21 * 10**14 + 1)


@pytest.mark.parametrize("s,c", [("1,0", "INVALID_AMOUNT"), (".5", "INVALID_AMOUNT"), ("5.", "INVALID_AMOUNT"),
                                 ("0.123456789", "AMOUNT_TOO_MANY_DECIMALS"), ("21000001", "AMOUNT_TOO_LARGE"),
                                 ("1%30", "PERCENT_NOT_ALLOWED")])
def test_bad_amounts(s, c):
    with pytest.raises(Zip321Error) as e:
        parse_amount(s)
    assert e.value.code == c


def test_build_single_puts_address_in_path():
    uri = build(Payment(ZTS, amount_zat=10**7, memo="Order #42", label="Coffee shop", message="Спасибо"))
    assert uri.startswith(f"zcash:{ZTS}?amount=0.1&memo=")
    assert "label=Coffee%20shop" in uri
    p = parse(uri).payments[0]
    assert (p.memo, p.label, p.message) == ("Order #42".encode(), "Coffee shop", "Спасибо")


def test_build_multi_uses_indices():
    uri = build([Payment(TM, amount_zat=1), Payment(ZTS, amount_zat=2, memo=b"\x00\xff")])
    assert uri.startswith(f"zcash:?address={TM}&amount=0.00000001&address.1={ZTS}")
    r = parse(uri)
    assert [p.index for p in r.payments] == [0, 1] and r.payments[1].memo == b"\x00\xff"
    assert r.total_zat == 3


def test_build_rejects_memo_to_transparent_and_long_memo():
    with pytest.raises(Zip321Error) as e:
        build(Payment(T1, memo="hi"))
    assert e.value.code == "MEMO_ON_TRANSPARENT"
    with pytest.raises(Zip321Error) as e:
        build(Payment(ZTS, memo="x" * 513))
    assert e.value.code == "MEMO_TOO_LONG"


def test_build_network_check():
    with pytest.raises(Zip321Error) as e:
        build(Payment(ZTS), network="main")
    assert e.value.code == "NETWORK_MISMATCH"


def test_build_rejects_bad_extra_params():
    with pytest.raises(Zip321Error):
        build(Payment(ZTS, other={"req-x": "1"}))
    uri = build(Payment(ZTS, other={"shop-id": "a b"}))
    assert parse(uri).payments[0].other == {"shop-id": "a b"}


def test_asset_roundtrip():
    from zip321.address import encode_unified

    ua = encode_unified("utest", {2: bytes(43), 3: bytes(range(43))})
    asset = Asset(0, 10055, bytes(range(66)))
    uri = build(Payment(ua, asset=asset))
    assert parse(uri).payments[0].asset == asset


def test_pct_encode_unicode_and_reserved():
    assert pct_encode("a b&c=d/é") == "a%20b%26c%3Dd%2F%C3%A9"


def test_random_text_roundtrip():
    rng = random.Random(321)
    alphabet = "abc XYZ 0189 &=?#/%+.-_~!$'()*,;:@ éж😀\t"
    for _ in range(200):
        label = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 30)))
        memo = bytes(rng.randrange(256) for _ in range(rng.randint(0, 512)))
        uri = build(Payment(ZTS, amount_zat=rng.randint(0, 21 * 10**14), memo=memo, label=label, message=label[::-1]))
        p = parse(uri).payments[0]
        assert (p.label, p.message, p.memo) == (label, label[::-1], memo)


def test_parse_errors_carry_param():
    with pytest.raises(Zip321Error) as e:
        parse(f"zcash:?address={ZTS}&address.3={T1}&memo.3=SGk")
    assert e.value.param == "memo.3"


def test_mixed_networks_and_context():
    assert code(f"zcash:?address={T1}&address.1={ZTS}") == "MIXED_NETWORKS"
    assert code(f"zcash:{ZTS}", network="test") is None
    assert code(f"zcash:{ZTS}", network="main") == "NETWORK_MISMATCH"


def test_syntax_only_mode_still_checks_memo_and_assets():
    assert code("zcash:t1fake?memo=SGk", check_addresses=False) == "MEMO_ON_TRANSPARENT"
    assert code("zcash:zs1fake?amount=1", check_addresses=False) is None
    assert code("zcash:zs1fake?amount=1") == "INVALID_ADDRESS"


def test_type_error():
    with pytest.raises(TypeError):
        parse(b"zcash:x")  # type: ignore[arg-type]


def test_build_takes_back_parsed_unknown_params_of_any_payment():
    # found by tests/test_fuzz.py: parse() keeps "foo.1" as written, build() used to reject it
    a = "zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn"
    uri = f"zcash:?address={a}&address.1={a}&foo.1=x%20y&flag.1"
    ps = [Payment(p.address, p.amount_zat, p.memo, p.label, p.message, p.asset, dict(p.other)) for p in parse(uri).payments]
    assert ps[1].other == {"foo.1": "x y", "flag.1": None}
    assert build(ps) == uri


def test_empty_parameter_name_is_reported_without_param():
    # found by the Python/JavaScript differential fuzz: Python said param '', JavaScript null
    exc = validate("zcash:zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn?amount=1&=x")
    assert exc.code == "INVALID_PARAM_NAME" and exc.param is None
