import json
from pathlib import Path

import pytest

from zip321 import decode_address, parse, require_orchard_issues, shielded_only_issues, transparent_parts
from zip321.cli import main

DATA = Path(__file__).parent / "data"
UA_ROWS = json.loads((DATA / "unified_address.json").read_text())[2:]
ZTS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"
UTEST = "utest16qthv653jvfv6m2jdr83976pdyy2k4ff9d50wktx0s8lhg55ymrx6fwsgmja58adfcvqsy2492kzp996raxf72sqkk5v4sv3w2n4ql0kj7greyfkuyvz6ar7dk6mzxfn7ru57jg5wv3zuqhckcmrwculyhmgexsm4j8ptyy4cvjxmkd4"
T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"
TM = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"
TEX = "tex1s2rt77ggv6q989lr49rkgzmh5slsksa9khdgte"


def ua_with(receivers):
    for row in UA_ROWS:
        if decode_address(row[6]).receivers == receivers:
            return row[6]
    raise LookupError(receivers)


UA_T_S_O = ua_with(("p2pkh", "sapling", "orchard"))
UA_S_O = ua_with(("sapling", "orchard"))
UA_O = ua_with(("orchard",))


@pytest.mark.parametrize("addr, parts", [
    (T1, ["p2pkh"]), (TM, ["p2pkh"]), (TEX, ["tex"]), (ZTS, []), (UTEST, []),
    (UA_S_O, []), (UA_O, []), (UA_T_S_O, ["p2pkh"]), (ua_with(("p2pkh", "orchard")), ["p2pkh"]),
])
def test_transparent_parts(addr, parts):
    assert transparent_parts(decode_address(addr)) == parts


def test_every_ua_vector_with_a_transparent_receiver_is_flagged():
    flagged = 0
    for row in UA_ROWS:
        info = decode_address(row[6])
        has_t = row[0] is not None or row[1] is not None  # p2pkh_bytes, p2sh_bytes
        assert bool(transparent_parts(info)) == has_t, row[6]
        flagged += has_t
    assert flagged > 0


def test_request_issues_point_at_the_right_payment():
    uri = f"zcash:?address={UA_S_O}&amount=1&address.1={UA_T_S_O}&amount.1=2&address.2={T1}&amount.2=3"
    issues = shielded_only_issues(parse(uri))
    assert [(i.payment, i.paramindex, i.code) for i in issues] == [
        (2, 1, "UA_TRANSPARENT_RECEIVER"), (3, 2, "TRANSPARENT_ADDRESS")]
    assert "ZIP 316" in issues[0].message and issues[1].to_json()["transparent"] == ["p2pkh"]


def test_fully_shielded_request_passes():
    assert shielded_only_issues(parse(f"zcash:?address={ZTS}&amount=1&address.1={UTEST}&amount.1=2")) == []


def test_works_on_requests_parsed_without_address_checks():
    req = parse(f"zcash:{TM}?amount=1", check_addresses=False)
    assert req.payments[0].info is None
    assert shielded_only_issues(req)[0].code == "TRANSPARENT_ADDRESS"


def test_cli_parse_shielded_only(capsys):
    assert main(["parse", f"zcash:{T1}?amount=1"]) == 0  # transparent is valid ZIP 321
    capsys.readouterr()
    assert main(["parse", "--shielded-only", f"zcash:{T1}?amount=1"]) == 1
    out, err = capsys.readouterr()
    assert "TRANSPARENT_ADDRESS" in err and "not fully shielded" in out
    assert main(["parse", "--shielded-only", f"zcash:{ZTS}?amount=1"]) == 0


def test_cli_parse_shielded_only_json(capsys):
    assert main(["parse", "--json", "--shielded-only", f"zcash:{UA_T_S_O}?amount=1"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["shielded_only"]["ok"] is False
    assert data["shielded_only"]["issues"][0]["code"] == "UA_TRANSPARENT_RECEIVER"
    assert main(["parse", "--json", "--shielded-only", f"zcash:{UA_O}?amount=1"]) == 0
    assert json.loads(capsys.readouterr().out)["shielded_only"] == {"ok": True, "issues": []}


def test_cli_make_and_qr_refuse_transparent(tmp_path, capsys):
    assert main(["make", "--shielded-only", "--to", TEX, "--amount", "1"]) == 1
    out, err = capsys.readouterr()
    assert out == "" and "TRANSPARENT_ADDRESS" in err
    png = tmp_path / "q.png"
    assert main(["qr", "--shielded-only", f"zcash:{UA_T_S_O}", "--png", str(png)]) == 1
    assert not png.exists() and "UA_TRANSPARENT_RECEIVER" in capsys.readouterr().err
    assert main(["qr", "--shielded-only", f"zcash:{UA_S_O}", "--png", str(png)]) == 0
    assert png.exists()


# ------------------------------------------------------------------ --require-orchard

UA_T_S = ua_with(("p2pkh", "sapling"))


@pytest.mark.parametrize("addr, flagged", [
    (T1, True), (TM, True), (TEX, True), (ZTS, True), (UA_T_S, True),
    (UA_S_O, False), (UA_O, False), (UA_T_S_O, False),
])
def test_require_orchard_per_address(addr, flagged):
    issues = require_orchard_issues(parse(f"zcash:{addr}"))
    assert bool(issues) == flagged
    if flagged:
        assert issues[0].code == "NO_ORCHARD_RECEIVER" and "Orchard" in issues[0].message


def test_every_ua_vector_without_orchard_is_flagged():
    for row in UA_ROWS:
        has_orchard = row[3] is not None  # orchard_raw_addr
        assert bool(require_orchard_issues(parse(f"zcash:{row[6]}"))) == (not has_orchard), row[6]


def test_require_orchard_points_at_the_right_payment():
    zs_main = "zs1qqqqqqqqqqqqqqqqqqcguyvaw2vjk4sdyeg0lc970u659lvhqq7t0np6hlup5lusxle75c8v35z"  # ZIP 321 example
    uri = f"zcash:?address={UA_O}&amount=1&address.1={zs_main}&amount.1=2&address.4={UA_T_S}&amount.4=3"
    issues = require_orchard_issues(parse(uri))
    assert [(i.payment, i.paramindex, i.kind, i.transparent) for i in issues] == [
        (2, 1, "sapling", ("sapling",)), (3, 4, "unified", ("p2pkh", "sapling"))]


def test_cli_require_orchard(tmp_path, capsys):
    assert main(["parse", "--require-orchard", f"zcash:{ZTS}?amount=1"]) == 1
    out, err = capsys.readouterr()
    assert "NO_ORCHARD_RECEIVER" in err and "without an Orchard receiver" in out
    assert main(["parse", "--require-orchard", f"zcash:{UA_T_S_O}?amount=1"]) == 0  # Orchard is there
    assert main(["parse", "--require-orchard", "--shielded-only", f"zcash:{UA_T_S_O}?amount=1"]) == 1  # but so is p2pkh
    capsys.readouterr()
    assert main(["parse", "--json", "--require-orchard", f"zcash:{UA_T_S}"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["require_orchard"]["issues"][0]["transparent"] == ["p2pkh", "sapling"] and "shielded_only" not in data
    assert main(["make", "--require-orchard", "--to", ZTS, "--amount", "1"]) == 1
    assert capsys.readouterr().out == ""
    png = tmp_path / "q.png"
    assert main(["qr", "--require-orchard", f"zcash:{UA_S_O}", "--png", str(png)]) == 0 and png.exists()
