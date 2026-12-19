import importlib.util
import json
from pathlib import Path

import pytest

from zip321 import CODES
from zip321.cli import main
from zip321.conformance import load_vectors
from zip321.lint import LANGS, SECTIONS, WARNINGS, explain, lint, messages

ROOT = Path(__file__).resolve().parents[1]
T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"
ZS = "zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn"
ZIP321_SECTIONS = {"URI Syntax", "URI Semantics", "Custom Assets", "ZEC Transfer Amount", "Query Keys", "Forward compatibility"}


def _sync_module():
    spec = importlib.util.spec_from_file_location("sync_messages", ROOT / "tools" / "sync_messages.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_code_has_section_and_three_languages():
    assert set(SECTIONS) == set(CODES)
    assert set(messages()) == set(CODES)
    for code in CODES:
        title, anchor, rule = SECTIONS[code]
        assert title in ZIP321_SECTIONS and anchor == title.lower().replace(" ", "-") and rule
        for lang in LANGS:
            assert messages()[code][lang], (code, lang)
    for tr in WARNINGS.values():
        assert set(tr) == set(LANGS)


def test_messages_json_matches_web_page():
    sync = _sync_module()
    web = sync.extract_errors((ROOT / "web" / "i18n.js").read_text(encoding="utf-8"))
    assert web == messages()
    assert (ROOT / "zip321" / "messages.json").read_text(encoding="utf-8") == sync.render()


@pytest.mark.parametrize("v", [v for v in load_vectors()["vectors"] if "placeholder-address" not in v.get("tags", ())], ids=lambda v: v["id"])
def test_first_finding_is_the_parser_error(v):
    report = lint(v["uri"], network=v.get("network"))
    if v["valid"]:
        assert report.ok and report.request is not None
    else:
        assert not report.ok and report.errors[0].code == v["error"] and not report.errors[0].after_fix


def test_lists_every_independent_problem():
    r = lint(f"zcash:{T1}?amount=1,5&memo=SGk&req-foo=1&amount.2=1&label=a%ZZ")
    assert [f.code for f in r.errors] == [
        "INVALID_AMOUNT", "UNKNOWN_REQUIRED_PARAM", "INVALID_PERCENT_ENCODING", "MISSING_ADDRESS", "MEMO_ON_TRANSPARENT",
    ]
    assert [f.after_fix for f in r.errors] == [False, True, True, True, True]


def test_duplicate_reports_the_later_one_and_goes_on():
    r = lint(f"zcash:{ZS}?amount=1&amount=2&memo=YQ==")
    assert [(f.code, f.param) for f in r.errors] == [("DUPLICATE_PARAM", "amount"), ("INVALID_MEMO", "memo")]


def test_bad_address_then_continues_without_address_checks():
    r = lint(f"zcash:{T1}x?amount=1&memo=SGk")
    assert [f.code for f in r.errors] == ["INVALID_ADDRESS", "MEMO_ON_TRANSPARENT"]
    assert r.address_checks_off


def test_fatal_errors_stop():
    assert [f.code for f in lint("bitcoin:abc?amount=1,5").errors] == ["NOT_ZCASH_URI"]
    assert [f.code for f in lint("zcash:?").errors] == ["NO_PAYMENTS"]


def test_no_infinite_loop_on_many_errors():
    uri = f"zcash:{ZS}?" + "&".join(f"req-x{i}=1" for i in range(40))
    assert len(lint(uri).errors) == 20


def test_warnings_on_valid_link():
    r = lint(f"zcash:?address={ZS}&memo=SGk&foo=bar")
    assert r.ok
    assert [c for c, _, _ in r.warnings] == ["MEMO_IS_PUBLIC", "UNKNOWN_PARAM_IGNORED", "ADDRESS_NOT_IN_PATH", "NO_NETWORK_CHECK"]
    assert [c for c, _, _ in lint(f"zcash:{ZS}?amount=1", network="main").warnings] == []


def test_explain_falls_back_to_english():
    assert explain("MEMO_TOO_LONG", "xx") == messages()["MEMO_TOO_LONG"]["en"]


@pytest.mark.parametrize("lang", LANGS)
def test_cli_lint_text(lang, capsys):
    assert main(["lint", "--lang", lang, f"zcash:{T1}?memo=SGk&amount=.5"]) == 1
    out = capsys.readouterr().out
    assert "INVALID_AMOUNT" in out and "MEMO_ON_TRANSPARENT" in out
    assert "https://zips.z.cash/zip-0321#zec-transfer-amount" in out
    assert messages()["MEMO_ON_TRANSPARENT"][lang] in out


def test_cli_lint_json_and_ok(capsys):
    assert main(["lint", "--json", "--lang", "kk", f"zcash:{T1}?amount=99999999"]) == 1
    d = json.loads(capsys.readouterr().out)
    assert d["ok"] is False and d["errors"][0]["code"] == "AMOUNT_TOO_LARGE"
    assert d["errors"][0]["section"] == "ZIP 321, ZEC Transfer Amount"
    assert d["errors"][0]["explanation"] == messages()["AMOUNT_TOO_LARGE"]["kk"]
    assert main(["lint", "--network", "main", f"zcash:{ZS}?amount=1"]) == 0
    assert capsys.readouterr().out.startswith("OK:")
