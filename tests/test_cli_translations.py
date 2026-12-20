"""`privacy` and `monitor` speak kk / ru / en: every key in every language, same placeholders, real output."""

import json
import re
import string

import pytest

from zip321 import cli, monitor
from zip321.clitext import LANGS, messages
from zip321.lint import LANGS as LINT_LANGS
from zip321.scan import explain_link

SAME_IN_ALL = {("monitor", "status_ok")}  # "OK" is used as is in Russian and Kazakh interfaces
CYRILLIC = re.compile(r"[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]")


def _fields(s):
    return sorted(f for _, f, _, _ in string.Formatter().parse(s) if f)


def entries():
    for section, keys in messages().items():
        if isinstance(keys, dict):
            for key, tr in keys.items():
                yield section, key, tr


def test_every_key_in_every_language_with_the_same_placeholders():
    assert set(LANGS) == set(LINT_LANGS)
    n = 0
    for section, key, tr in entries():
        assert set(tr) == set(LANGS), (section, key)
        for lang in LANGS:
            assert tr[lang].strip(), (section, key, lang)
            assert _fields(tr[lang]) == _fields(tr["en"]), (section, key, lang)
        if (section, key) not in SAME_IN_ALL:
            assert tr["ru"] != tr["en"] and tr["kk"] != tr["en"], (section, key)
            assert CYRILLIC.search(tr["ru"]) and CYRILLIC.search(tr["kk"]), (section, key)
        n += 1
    assert n >= 30


def test_kazakh_is_not_russian():
    for section, key, tr in entries():
        if (section, key) not in SAME_IN_ALL and len(tr["en"]) > 12:
            assert tr["kk"] != tr["ru"], (section, key)


LINKS = [
    "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1&label=Shop&message=Thanks",
    "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?amount=0.1&memo=T3JkZXIgNDI",
    "zcash:?address=tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU&amount=1"
    "&address.1=ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez&amount.1=2",
]


@pytest.mark.parametrize("uri", LINKS)
def test_privacy_lines_match_across_languages(uri):
    en = explain_link(uri)
    assert explain_link(uri, "en") == en
    for lang in ("ru", "kk"):
        out = explain_link(uri, lang)
        assert len(out) == len(en)
        for a, b in zip(en, out):
            assert a != b and CYRILLIC.search(b), (lang, b)
            for num in re.findall(r"\d+(?:\.\d+)?", a):
                assert num in b, (lang, num, b)


def test_privacy_cli_lang(capsys):
    assert cli.main(["privacy", "--lang", "kk", LINKS[0]]) == 0
    out = capsys.readouterr().out
    assert "ашық (transparent) мекенжай" in out and "Кеңес:" in out
    assert cli.main(["privacy", "--lang", "ru", LINKS[1]]) == 0
    assert "защищённый адрес (sapling)" in capsys.readouterr().out


def _report():
    def call(host, port, timeout, tls):
        if host == "down":
            raise OSError("refused")
        return {"chain_name": "test" if host == "odd" else "main", "block_height": {"a": 100, "b": 80}.get(host, 100),
                "vendor": "ECC LightWalletD", "version": "v0.7.0"}
    eps = [monitor.Endpoint(h) for h in ("a", "b", "down", "odd")]
    return monitor.run_once(eps, max_lag=3, call=call)


@pytest.mark.parametrize("lang", LANGS)
def test_monitor_table_in_each_language(lang):
    rep = _report()
    text = monitor.format_report(rep, lang)
    assert len(text.splitlines()) == len(monitor.format_report(rep).splitlines())
    assert "20" in text and "'test'" in text and "1" in text.splitlines()[-1]
    if lang != "en":
        assert all(CYRILLIC.search(x) for x in text.splitlines()[-1:])
        assert "blocks behind" not in text and "healthy" not in text
    # JSON keeps the English problem strings for machines
    assert json.loads(json.dumps(rep))["endpoints"][1]["problems"] == ["20 blocks behind the highest main endpoint (limit 3)"]
