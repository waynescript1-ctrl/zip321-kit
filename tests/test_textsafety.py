"""Text safety warnings for memo, label and message (zip321/textsafety.py and its JS port)."""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from zip321 import build, check_invoice, parse, text_safety_issues, text_warnings
from zip321.cli import main
from zip321.lint import format_report, lint, text_messages
from zip321.textsafety import CODES, LABEL_MAX
from zip321.uri import Payment

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
ZTS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"
TM = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"
T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"

CASES = [
    # (text, expected codes)
    ("Coffee shop", []),
    ("Order 42: 2 × latte, 1 croissant", []),
    ("Ресторан «Қазына»", []),  # Kazakh Cyrillic only
    ("Café Ωmega", ["TEXT_MIXED_SCRIPT"]),  # Greek + Latin in one word
    ("Zсash Foundation", ["TEXT_MIXED_SCRIPT"]),  # Cyrillic "с" (U+0441)
    ("Zcash Сафе", []),  # two words, one script each
    ("invoice\u202egpj.exe", ["TEXT_BIDI_CONTROL"]),
    ("a\u2066b\u2069", ["TEXT_BIDI_CONTROL"]),
    ("Zca\u200bsh", ["TEXT_INVISIBLE_CHAR"]),
    ("\ufeffhello", ["TEXT_INVISIBLE_CHAR"]),
    ("soft\u00adhyphen", ["TEXT_INVISIBLE_CHAR"]),
    ("tag\U000e0041", ["TEXT_INVISIBLE_CHAR"]),
    ("nul\x00", ["TEXT_INVISIBLE_CHAR"]),
    ("two\nlines\tand tab", []),  # ordinary whitespace
    ("family 👨\u200d👩\u200d👧", []),  # zero-width joiner inside an emoji sequence
    ("a\u200db", ["TEXT_INVISIBLE_CHAR"]),  # zero-width joiner between letters
    ("می\u200cخواهم", []),  # zero-width non-joiner in Persian
    (f"send the rest to {T1}", ["TEXT_EMBEDDED_ADDRESS"]),
    (f"or pay {ZTS.upper()}", ["TEXT_EMBEDDED_ADDRESS"]),  # QR upper-case form
    ("open zcash:t1abc instead", ["TEXT_EMBEDDED_ADDRESS"]),
    ("ZCASH: we accept it", ["TEXT_EMBEDDED_ADDRESS"]),
    ("t1" + "l" * 33, []),  # "l" is not Base58
    ("x" + T1, []),  # glued to a letter: not a separate address
    ("Zс\u202eash \u200b" + T1, ["TEXT_BIDI_CONTROL", "TEXT_INVISIBLE_CHAR", "TEXT_MIXED_SCRIPT", "TEXT_EMBEDDED_ADDRESS"]),
    ("\u212aelvin", []),  # Kelvin sign: Letterlike Symbols, not Latin here; IGNORECASE must not fold it
]


@pytest.mark.parametrize("text, codes", CASES)
def test_text_warnings(text, codes):
    assert [c for c, _ in text_warnings(text)] == codes


def test_details_name_the_characters_and_the_word():
    w = dict(text_warnings("Zс\u202eash \u200b\u2060 " + T1))
    assert w["TEXT_BIDI_CONTROL"] == "U+202E"
    assert w["TEXT_INVISIBLE_CHAR"] == "U+200B, U+2060"
    assert w["TEXT_MIXED_SCRIPT"].endswith("(Latin+Cyrillic)")
    assert w["TEXT_EMBEDDED_ADDRESS"] == "t1VmmGiyjVNeCj…Vby9yC"


def test_request_issues_cover_memo_label_message_per_payment():
    pays = [
        Payment(TM, 100, label="Shop"),
        Payment(ZTS, 200, memo="pay t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC too".encode(), label="Z" * (LABEL_MAX + 1), message="ok\u202e"),
    ]
    uri = build(pays)
    issues = text_safety_issues(parse(uri))
    assert [(i.payment, i.param, i.code) for i in issues] == [
        (2, "memo.1", "TEXT_EMBEDDED_ADDRESS"),
        (2, "label.1", "LABEL_TOO_LONG"),
        (2, "message.1", "TEXT_BIDI_CONTROL"),
    ]
    assert issues[1].detail == f"{LABEL_MAX + 1} > {LABEL_MAX}"
    assert text_safety_issues(parse(build(Payment(ZTS, 1, label="Z" * LABEL_MAX)))) == []


def test_binary_memo_is_not_read_as_text():
    assert text_safety_issues(parse(f"zcash:{ZTS}?memo=_wD-")) == []  # FF 00 FE: not UTF-8


def test_warnings_do_not_invalidate_the_link():
    uri = f"zcash:{ZTS}?amount=1&label=Z%D1%81ash&message=%E2%80%AE"
    req = parse(uri)  # no exception
    assert [i.code for i in text_safety_issues(req)] == ["TEXT_MIXED_SCRIPT", "TEXT_BIDI_CONTROL"]
    r = lint(uri, network="test")
    assert r.ok
    assert [(c, p) for c, p, _ in r.warnings] == [("TEXT_MIXED_SCRIPT", "label"), ("TEXT_BIDI_CONTROL", "message")]


@pytest.mark.parametrize("lang, word", [("en", "mixes alphabets"), ("ru", "смешаны алфавиты"), ("kk", "әліпбилер араласқан")])
def test_lint_explains_in_three_languages(lang, word):
    r = lint(f"zcash:{ZTS}?label=Z%D1%81ash", network="test")
    text = format_report(r, lang)
    assert word in text and "(label)" in text and "[Zсash (Latin+Cyrillic)]" in text
    js = r.to_json(lang)["warnings"][0]
    assert js["code"] == "TEXT_MIXED_SCRIPT" and word in js["explanation"] and js["detail"] == "Zсash (Latin+Cyrillic)"


def test_every_code_has_three_translations():
    msgs = text_messages()
    assert set(msgs) == set(CODES)
    assert all(msgs[c].get(lang) for c in CODES for lang in ("en", "ru", "kk"))


def test_cli_lint_and_parse_show_text_warnings(capsys):
    uri = f"zcash:{ZTS}?amount=1&message=send%20to%20{T1}"
    assert main(["lint", "--network", "test", "--lang", "ru", uri]) == 0  # still valid
    assert "мошенников" in capsys.readouterr().out
    assert main(["lint", "--network", "test", uri]) == 0
    assert "phishing" in capsys.readouterr().out
    assert main(["parse", uri]) == 0
    assert "TEXT_EMBEDDED_ADDRESS" in capsys.readouterr().err


def test_check_invoice_reports_text_warnings_without_changing_the_verdict(tmp_path, capsys):
    uri = f"zcash:{TM}?amount=1&label=%E2%80%AEpohS"
    inv = {"network": "test", "payments": [{"address": TM, "amount": "1"}]}
    rep = check_invoice(uri, inv)
    assert rep.ok and [w.code for w in rep.warnings] == ["TEXT_BIDI_CONTROL"]
    assert rep.to_json("kk")["warnings"][0]["message"].startswith("Мәтін бағытын")
    f = tmp_path / "inv.json"
    f.write_text(json.dumps(inv), encoding="utf-8")
    assert main(["check-invoice", uri, "--invoice", str(f)]) == 0
    out = capsys.readouterr().out
    assert "! payment 1, label: Contains a bidirectional control character" in out and "[U+202E]" in out


# ------------------------------------------------------------------ JavaScript port

def _node(script: str, payload):
    r = subprocess.run([NODE, "-e", script], input=json.dumps(payload).encode(), capture_output=True, cwd=ROOT, timeout=120)
    assert r.returncode == 0, r.stderr.decode()
    return json.loads(r.stdout)


def _random_texts(n: int, seed: int = 316) -> list[str]:
    rng = random.Random(seed)
    pieces = ["a", "Z", "с", "а", "Ω", "é", " ", "\u202e", "\u2067", "\u200b", "\u200d", "\u200c", "\ufeff", "\x00", "\n", "👨", "\ufe0f",
              "می", "қ", "zcash:", T1, ZTS, ZTS.upper(), "t1", "u1", "1", "x", "\u0301", "\U000e0041", "\u212a", "ſ"]
    return ["".join(rng.choice(pieces) for _ in range(rng.randint(0, 8))) for _ in range(n)]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_js_text_warnings_equal_python():
    texts = [t for t, _ in CASES] + _random_texts(2000)
    js = _node("const Z=require('./web/zip321.js');const t=JSON.parse(require('fs').readFileSync(0,'utf8'));"
               "process.stdout.write(JSON.stringify(t.map(Z.textWarnings)))", texts)
    for text, got in zip(texts, js):
        assert got == [list(w) for w in text_warnings(text)], repr(text)
    assert sum(bool(x) for x in js) > 500


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_js_text_safety_issues_equal_python():
    rng = random.Random(173)
    texts = _random_texts(300, seed=7)
    uris = []
    for _ in range(150):
        pays = [Payment(ZTS, rng.randint(0, 10**8), memo=rng.choice(texts).encode() if rng.random() < .5 else None,
                        label=rng.choice(texts + ["Z" * 70]), message=rng.choice(texts)) for _ in range(rng.randint(1, 3))]
        try:
            uris.append(build(pays))
        except Exception:  # noqa: BLE001 - a memo over 512 bytes
            continue
    uris.append(f"zcash:{ZTS}?memo=_wD-&label=ok")
    js = _node("const Z=require('./web/zip321.js');const u=JSON.parse(require('fs').readFileSync(0,'utf8'));"
               "process.stdout.write(JSON.stringify(u.map(x=>Z.textSafetyIssues(Z.parse(x)))))", uris)
    for uri, got in zip(uris, js):
        assert got == [i.to_json() for i in text_safety_issues(parse(uri))], uri
    assert any(got for got in js)
