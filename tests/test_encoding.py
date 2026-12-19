import base64
import json
import os
from pathlib import Path

import pytest

from zip321.encoding import (
    EncodingError,
    b64url_decode,
    b64url_encode,
    base58check_decode,
    base58check_encode,
    bech32_decode,
    bech32_encode,
)
from zip321.f4jumble import f4jumble, f4jumble_inv

DATA = Path(__file__).parent / "data"

# BIP 173 / BIP 350 valid test strings
BECH32_VALID = ["A12UEL5L", "a12uel5l", "abcdef1qpzry9x8gf2tvdw0s3jn54khce6mua7lmqqqxw", "split1checkupstagehandshakeupstreamerranterredcaperred2y9e3w"]
BECH32M_VALID = ["A1LQFN3A", "a1lqfn3a", "abcdef1l7aum6echk45nj3s0wdvt2fg8x9yrzpqzd3ryx", "split1checkupstagehandshakeupstreamerranterredcaperredlc445v"]
BECH32_INVALID = ["pzry9x0s0muk", "1pzry9x0s0muk", "x1b4n0q5v", "li1dgmt3", "A1G7SGD8", "a12UEL5L", "abc1rzg"]


@pytest.mark.parametrize("s", BECH32_VALID)
def test_bech32_valid(s):
    hrp, _, variant = bech32_decode(s)
    assert variant == "bech32" and hrp == s.lower()[: s.lower().rfind("1")]


@pytest.mark.parametrize("s", BECH32M_VALID)
def test_bech32m_valid(s):
    assert bech32_decode(s)[2] == "bech32m"


@pytest.mark.parametrize("s", BECH32_INVALID)
def test_bech32_invalid(s):
    with pytest.raises(EncodingError):
        bech32_decode(s)


def test_bech32_roundtrip_both_variants():
    payload = bytes(range(43))
    for variant in ("bech32", "bech32m"):
        s = bech32_encode("zs", payload, variant)
        assert bech32_decode(s) == ("zs", payload, variant)


def test_base58check_roundtrip_and_leading_zeros():
    for body in (b"\x00\x00abc", bytes([0x1C, 0xB8]) + bytes(20), b"\xff" * 30):
        assert base58check_decode(base58check_encode(body)) == body


def test_base58check_detects_typo():
    s = base58check_encode(bytes([0x1C, 0xB8]) + bytes(range(20)))
    bad = s[:-1] + ("2" if s[-1] != "2" else "3")
    with pytest.raises(EncodingError):
        base58check_decode(bad)


@pytest.mark.parametrize("n", range(0, 40))
def test_b64url_matches_stdlib(n):
    data = os.urandom(n)
    ours = b64url_encode(data)
    assert ours == base64.urlsafe_b64encode(data).decode().rstrip("=")
    assert b64url_decode(ours) == data


@pytest.mark.parametrize("s", ["SGk=", "SA==", "a+bc", "a/bc", "SGkhA", "SGl", "SG k", "SGk\n"])
def test_b64url_strict_rejects(s):
    with pytest.raises(EncodingError):
        b64url_decode(s)


def test_f4jumble_official_vectors():
    rows = json.loads((DATA / "f4jumble.json").read_text())[2:]
    assert len(rows) >= 8
    for normal, jumbled in rows:
        assert f4jumble(bytes.fromhex(normal)).hex() == jumbled
        assert f4jumble_inv(bytes.fromhex(jumbled)).hex() == normal


def test_f4jumble_length_limits():
    with pytest.raises(ValueError):
        f4jumble(bytes(37))
    assert f4jumble_inv(f4jumble(bytes(38))) == bytes(38)
