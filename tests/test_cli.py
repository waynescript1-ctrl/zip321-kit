import json
import subprocess
import sys
from pathlib import Path

from zip321 import parse
from zip321.cli import main

ROOT = Path(__file__).resolve().parents[1]
ZTS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"
T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"


def test_make_prints_uri_and_svg(capsys):
    assert main(["make", "--to", ZTS, "--amount", "0.1", "--memo", "Order #42", "--label", "Coffee shop"]) == 0
    out, err = capsys.readouterr()
    uri, svg = out.split("\n", 1)
    assert uri == f"zcash:{ZTS}?amount=0.1&memo=T3JkZXIgIzQy&label=Coffee%20shop"
    assert svg.startswith("<?xml") and "<svg" in svg and svg.rstrip().endswith("</svg>")
    assert "memo is readable by anyone" in err
    assert parse(uri).payments[0].memo == b"Order #42"


def test_make_svg_file_and_terminal(tmp_path, capsys):
    f = tmp_path / "qr.svg"
    assert main(["make", "--to", T1, "--amount", "1", "--svg", str(f), "--terminal"]) == 0
    out, _ = capsys.readouterr()
    assert out.splitlines()[0] == f"zcash:{T1}?amount=1"
    assert "\u2588" in out and f.read_text().startswith("<?xml")


def test_make_explains_errors(capsys):
    assert main(["make", "--to", T1, "--memo", "hi"]) == 1
    err = capsys.readouterr().err
    assert "MEMO_ON_TRANSPARENT" in err and "Transparent addresses cannot receive memos" in err
    assert main(["make", "--to", T1, "--amount", "1,5"]) == 1
    assert "INVALID_AMOUNT" in capsys.readouterr().err
    assert main(["make", "--to", ZTS, "--network", "main"]) == 1
    assert "NETWORK_MISMATCH" in capsys.readouterr().err


def test_make_memo_hex(capsys):
    assert main(["make", "--to", ZTS, "--memo-hex", "f600", "--svg", "-"]) == 0
    uri = capsys.readouterr().out.splitlines()[0]
    assert parse(uri).payments[0].memo == b"\xf6\x00"


def test_parse_human_and_json(capsys):
    uri = f"zcash:?address={T1}&amount=1&address.1={ZTS}&memo.1=SGk&label.1=Caf%C3%A9&x=1&address.2={ZTS}&x.2"
    assert main(["parse", uri]) == 1  # mixed networks
    assert "MIXED_NETWORKS" in capsys.readouterr().err
    uri = f"zcash:{ZTS}?amount=1.5&memo=SGk&label=Caf%C3%A9&shop=7&req-asset=AEcnAAAAAAAAAADerb7v3q2-796tvu_erb7v3q2-796tvu_erb7v3q2-7xEiM0RVZneImQCqu8zd7v8AESIzRFVmd4iZqrvM3e7_"
    assert main(["parse", uri]) == 1
    assert "AMOUNT_WITH_ASSET" in capsys.readouterr().err
    uri = f"zcash:{ZTS}?amount=1.5&memo=SGk&label=Caf%C3%A9&message=m&shop=7"
    assert main(["parse", uri]) == 0
    out = capsys.readouterr().out
    assert "1.5 ZEC (150000000 zatoshi)" in out and "'Hi'" in out and "Café" in out and "ignored: shop" in out
    assert main(["parse", "--json", uri]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["payments"][0]["address_info"]["kind"] == "sapling"
    assert main(["parse", "--json", "zcash:"]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "EMPTY_REQUEST"


def test_parse_binary_memo(capsys):
    assert main(["parse", f"zcash:{ZTS}?memo=_w"]) == 0
    assert "0xff" in capsys.readouterr().out


def test_address_command(capsys):
    assert main(["address", T1]) == 0
    assert json.loads(capsys.readouterr().out)["kind"] == "p2pkh"
    assert main(["address", "nope"]) == 1


def test_conformance_command_builtin(capsys):
    assert main(["conformance"]) == 0
    out = capsys.readouterr().out
    assert "failed 0" in out and "skipped 2" in out
    assert main(["conformance", "--json", "--include-placeholders"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["failed"] == 0 and rep["skipped"] == 0 and rep["passed"] == rep["total"]
    assert main(["conformance", "--list", "--only-tag", "asset"]) == 0
    assert "asset-ua-orchard" in capsys.readouterr().out


def test_conformance_reports_failing_parser(tmp_path, capsys):
    lax = tmp_path / "lax.py"
    lax.write_text('import json; print(json.dumps({"ok": True}))\n')
    rc = main(["conformance", "--only-tag", "memo", "-j", "4", "--", f'"{sys.executable}"', f'"{lax}"'])
    out = capsys.readouterr().out
    assert rc == 1 and "FAIL memo-padded" in out


def test_module_entry_point():
    r = subprocess.run([sys.executable, "-m", "zip321", "parse", f"zcash:{T1}?amount=2"], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0 and "2 ZEC" in r.stdout


def test_adapter_stdin(tmp_path):
    r = subprocess.run([sys.executable, "-m", "zip321", "adapter"], input=f"zcash:{T1}?memo=SGk\n".encode(),
                       capture_output=True, cwd=ROOT)
    assert json.loads(r.stdout)["error"] == "MEMO_ON_TRANSPARENT"


def test_memo_encode_decode_round_trip(capsys):
    assert main(["memo", "encode", "Счёт 42"]) == 0
    enc = json.loads(capsys.readouterr().out)
    assert enc["base64url"] == "0KHRh9GR0YIgNDI" and enc["bytes"] == 11 and enc["remaining"] == 501
    assert enc["zip302"] == "text"
    assert main(["memo", "decode", enc["base64url"]]) == 0
    dec = json.loads(capsys.readouterr().out)
    assert dec["text"] == "Счёт 42" and dec["hex"] == "Счёт 42".encode().hex()
    # the same memo the parser reads out of a link
    assert parse(f"zcash:{ZTS}?memo={enc['base64url']}").payments[0].memo == "Счёт 42".encode()


def test_memo_binary_and_zip302_kinds(capsys):
    assert main(["memo", "decode", "_w"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["text"] is None and out["hex"] == "ff" and out["zip302"] == "arbitrary-data"
    assert main(["memo", "decode", "9gAA"]) == 0
    assert json.loads(capsys.readouterr().out)["zip302"] == "no-memo"
    assert main(["memo", "decode", "--", "-AA"]) == 0
    assert json.loads(capsys.readouterr().out)["zip302"] == "reserved"


def test_memo_rejects_bad_input(capsys):
    assert main(["memo", "decode", "a+b"]) == 1
    assert "INVALID_MEMO" in capsys.readouterr().err
    assert main(["memo", "decode", "YQ=="]) == 1
    assert main(["memo", "decode", "YR"]) == 1  # non-canonical trailing bits
    assert main(["memo", "encode", "x" * 513]) == 1
    assert "MEMO_TOO_LONG" in capsys.readouterr().err
    assert main(["memo", "encode", "x" * 512]) == 0
    assert json.loads(capsys.readouterr().out)["remaining"] == 0
