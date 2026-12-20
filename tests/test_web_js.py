"""Cross-checks between the Python library and the JavaScript used by the web page (needs Node.js)."""

import json
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from zip321 import CODES, Payment, build, parse
from zip321.conformance import load_vectors
from zip321.qr import qr_matrix

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js not installed")


def node(script: str, payload) -> object:
    r = subprocess.run([NODE, "-e", script], input=json.dumps(payload).encode(), capture_output=True, cwd=ROOT, timeout=300)
    assert r.returncode == 0, r.stderr.decode()
    return json.loads(r.stdout)


RUN_VECTORS = r"""
const Z = require('./web/zip321.js');
const vs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const out = vs.map(v => {
  const ph = (v.tags || []).includes('placeholder-address');
  try { return Z.toJSON(Z.parse(v.uri, { network: v.network || null, checkAddresses: !ph })); }
  catch (e) { if (!(e instanceof Z.Zip321Error)) throw e; return { ok: false, error: e.code, param: e.param }; }
});
process.stdout.write(JSON.stringify(out));
"""


def test_js_parser_passes_every_vector_with_same_codes():
    from zip321.conformance import compare

    vectors = load_vectors()["vectors"]
    results = node(RUN_VECTORS, vectors)
    failures = [(v["id"], r) for v, r in zip(vectors, results) if not compare(v, r, strict_codes=True).passed]
    assert not failures


def test_js_and_python_agree_on_error_params():
    from zip321.cli import adapter_output
    from zip321.conformance import vector_env

    vectors = [v for v in load_vectors()["vectors"] if not v["valid"]]
    results = node(RUN_VECTORS, vectors)
    for v, r in zip(vectors, results):
        env = vector_env(v)
        py = adapter_output(v["uri"], env.get("ZIP321_NETWORK"), env.get("ZIP321_SKIP_ADDRESS_CHECK") == "1")
        assert (r["error"], r["param"]) == (py["error"], py["param"]), v["id"]


def test_js_builder_matches_python_builder():
    rng = random.Random(7)
    addrs = ["ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"]
    cases = []
    for _ in range(60):
        n = rng.randint(1, 3)
        ps = []
        for _ in range(n):
            text = "".join(rng.choice("ab Z9&=?#%+é😀/") for _ in range(rng.randint(0, 12)))
            ps.append({"address": addrs[0], "amountZat": str(rng.randint(0, 21 * 10**14)), "memo": text, "label": text[::-1], "message": text})
        cases.append(ps)
    js = node("const Z=require('./web/zip321.js');const c=JSON.parse(require('fs').readFileSync(0,'utf8'));"
              "process.stdout.write(JSON.stringify(c.map(ps=>Z.build(ps))))", cases)
    for ps, uri in zip(cases, js):
        py = build([Payment(p["address"], int(p["amountZat"]), p["memo"], p["label"], p["message"]) for p in ps])
        assert uri == py
        assert len(parse(uri).payments) == len(ps)


def test_js_qr_matrix_equals_python():
    texts = ["zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1",
             "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?amount=0.1&memo=" + "QQ" * 200,
             "zcash:?address=x&label=%D0%9F%D1%80%D0%B8%D0%B2%D0%B5%D1%82"]
    script = r"""
const vm = require('vm'); const fs = require('fs');
const ctx = {}; vm.createContext(ctx); vm.runInContext(fs.readFileSync('web/qrcodegen.js', 'utf8') + ';this.q=qrcodegen;', ctx);
const texts = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(texts.map(t => { const qr = ctx.q.QrCode.encodeText(t, ctx.q.QrCode.Ecc.MEDIUM);
  const m = []; for (let y = 0; y < qr.size; y++) { const r = []; for (let x = 0; x < qr.size; x++) r.push(qr.getModule(x, y)); m.push(r); } return m; })));
"""
    for text, m in zip(texts, node(script, texts)):
        assert m == qr_matrix(text, "M")


def test_translations_complete():
    script = "const {I18N, ERRORS, TEXTWARN} = require('./web/i18n.js'); process.stdout.write(JSON.stringify({I18N, ERRORS, TEXTWARN}))"
    d = node(script, None)
    langs = ("en", "ru", "kk")
    assert set(d["I18N"]) == set(langs)
    keys = set(d["I18N"]["en"])
    for lang in langs:
        assert set(d["I18N"][lang]) == keys, lang
        assert len(d["I18N"][lang]["privacy"]) == len(d["I18N"]["en"]["privacy"])
    assert set(d["ERRORS"]) == set(CODES)
    for code, tr in d["ERRORS"].items():
        assert all(tr.get(lang) for lang in langs), code
    from zip321.textsafety import CODES as TEXT_CODES

    assert set(d["TEXTWARN"]) == set(TEXT_CODES)
    for code, tr in d["TEXTWARN"].items():
        assert all(tr.get(lang) for lang in langs), code


def test_page_has_no_external_resources():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html
    assert "connect-src 'none'" in html
    for f in ("app.js", "zip321.js", "i18n.js", "invoice.js"):
        src = (WEB / f).read_text(encoding="utf-8")
        assert "fetch(" not in src and "XMLHttpRequest" not in src and "localStorage" not in src
        assert ".innerHTML" not in src


BROWSERS = [p for p in (
    os.environ.get("ZIP321_BROWSER"),
    shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
) if p and Path(p).exists()]


@pytest.mark.skipif(not BROWSERS, reason="no Chrome/Chromium/Edge found")
@pytest.mark.parametrize("page", ["web/index.html", "dist/zip321-kit.html"])
def test_page_end_to_end_headless(page):
    env = dict(os.environ, ZIP321_PAGE=page)
    r = subprocess.run([NODE, "--experimental-websocket", str(ROOT / "tools" / "browser_check.js"), BROWSERS[0]],
                       capture_output=True, text=True, timeout=180, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "FAIL" not in r.stdout


RUN_INVOICE = r"""
const INV = require('./web/invoice.js');
const { INVOICE, ERRORS } = require('./web/i18n.js');
const vs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const out = vs.map(v => {
  const r = INV.checkInvoice(v.uri, v.invoice);
  r.messages = {};
  for (const lang of ['en', 'ru', 'kk']) r.messages[lang] = r.findings.map(f => INV.render(f, lang, INVOICE, ERRORS));
  return r;
});
process.stdout.write(JSON.stringify(out));
"""


def test_js_invoice_check_equals_python():
    from zip321.invoice import check_invoice

    vectors = json.loads((ROOT / "zip321" / "vectors" / "invoice-vectors.json").read_text(encoding="utf-8"))["vectors"]
    results = node(RUN_INVOICE, vectors)
    for v, js in zip(vectors, results):
        py = check_invoice(v["uri"], v["invoice"])
        assert js["ok"] == py.ok, v["id"]
        assert [{k: f[k] for k in ("code", "ok", "line", "payment", "values")} for f in js["findings"]] == [
            {k: f.to_json()[k] for k in ("code", "ok", "line", "payment", "values")} for f in py.findings
        ], v["id"]
        assert js["rows"] == [r.to_json() for r in py.rows], v["id"]
        for lang in ("en", "ru", "kk"):
            assert js["messages"][lang] == [f.message(lang) for f in py.findings], (v["id"], lang)


def test_js_invoice_refuses_the_same_bad_invoices():
    bad = [
        "not json",
        {"payments": []},
        [{"address": "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU", "amount": 1}],
        [{"address": "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU", "amout": "1"}],
        [{"address": "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"}, {"address": "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"}],
        [{"address": "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU", "memo_hex": "4 8"}],
    ]
    script = r"""
const INV = require('./web/invoice.js');
const xs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(xs.map(x => { try { INV.loadInvoice(x); return 'accepted'; } catch (e) { return e instanceof INV.InvoiceError ? 'refused' : String(e); } })));
"""
    assert node(script, bad) == ["refused"] * len(bad)


def test_page_invoice_examples_are_the_vectors():
    import re

    vectors = {v["id"]: v for v in json.loads((ROOT / "zip321" / "vectors" / "invoice-vectors.json").read_text(encoding="utf-8"))["vectors"]}
    app = (WEB / "app.js").read_text(encoding="utf-8")
    for vid in ("extra-recipient-same-total", "amount-moved-between-recipients", "ua-with-attacker-orchard", "missing-zero"):
        v = vectors[vid]
        assert f'uri: "{v["uri"]}"' in app, vid
        for p in v["invoice"]["payments"]:
            assert re.search(r'address: "%s", amount: "%s"' % (p["address"], re.escape(p["amount"])), app), vid


def test_js_qr_file_name_equals_python():
    from zip321.qr import qr_filename

    uris = ["zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1", "zcash:?address=x&label=Caf%C3%A9", "zcash:é😀"]
    js = node("const Z=require('./web/zip321.js');const u=JSON.parse(require('fs').readFileSync(0,'utf8'));"
              "process.stdout.write(JSON.stringify(u.flatMap(x=>[Z.qrFileName(x,'png'),Z.qrFileName(x,'svg')])))", uris)
    assert js == [qr_filename(u, ext) for u in uris for ext in ("png", "svg")]


def test_js_shielded_only_equals_python():
    from zip321 import shielded_only_issues

    rows = json.loads((ROOT / "tests" / "data" / "unified_address.json").read_text())[2:]
    addrs = [r[6] for r in rows] + ["t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC", "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU",
                                    "tex1s2rt77ggv6q989lr49rkgzmh5slsksa9khdgte",
                                    "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"]
    uris = [f"zcash:{a}" for a in addrs]
    uris.append("zcash:?address=t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC&amount=1&address.3=" + rows[0][6] + "&amount.3=2")
    script = r"""
const Z = require('./web/zip321.js');
const us = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(us.map(u => Z.shieldedOnlyIssues(Z.parse(u)))));
"""
    js = node(script, uris)
    for uri, got in zip(uris, js):
        py = [{k: i.to_json()[k] for k in ("payment", "paramindex", "address", "kind", "transparent", "code")} for i in shielded_only_issues(parse(uri))]
        assert got == py, uri
    assert sum(bool(x) for x in js) > 3 and sum(not x for x in js) > 3


def test_js_require_orchard_equals_python():
    from zip321 import require_orchard_issues

    rows = json.loads((ROOT / "tests" / "data" / "unified_address.json").read_text())[2:]
    addrs = [r[6] for r in rows] + ["t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC", "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU",
                                    "tex1s2rt77ggv6q989lr49rkgzmh5slsksa9khdgte",
                                    "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"]
    uris = [f"zcash:{a}" for a in addrs]
    uris.append("zcash:?address=t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC&amount=1&address.3=" + rows[0][6] + "&amount.3=2")
    script = r"""
const Z = require('./web/zip321.js');
const us = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(us.map(u => Z.requireOrchardIssues(Z.parse(u)))));
"""
    js = node(script, uris)
    for uri, got in zip(uris, js):
        py = [{k: i.to_json()[k] for k in ("payment", "paramindex", "address", "kind", "transparent", "code")} for i in require_orchard_issues(parse(uri))]
        assert got == py, uri
    assert sum(bool(x) for x in js) > 3 and sum(not x for x in js) > 3


def test_js_keeps_a_leading_byte_order_mark_like_python():
    # TextDecoder drops a leading U+FEFF unless ignoreBOM is set; Python keeps it. Found by the text-safety cross-check.
    uri = "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?label=%EF%BB%BFShop&message=%EF%BB%BF"
    js = node("const Z=require('./web/zip321.js');const u=JSON.parse(require('fs').readFileSync(0,'utf8'));"
              "process.stdout.write(JSON.stringify(Z.toJSON(Z.parse(u))))", uri)
    p = parse(uri).payments[0]
    assert (js["payments"][0]["label"], js["payments"][0]["message"]) == (p.label, p.message) == ("\ufeffShop", "\ufeff")


def test_js_invoice_text_warnings_equal_python():
    from zip321.invoice import check_invoice

    tm = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"
    cases = [
        {"uri": f"zcash:{tm}?amount=1&label=%E2%80%AEpohS&message=to%20t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC", "invoice": {"network": "test", "payments": [{"address": tm, "amount": "1"}]}},
        {"uri": f"zcash:{tm}?amount=1", "invoice": {"network": "test", "payments": [{"address": tm, "amount": "1"}]}},
        {"uri": "zcash:x", "invoice": {"network": "test", "payments": [{"address": tm, "amount": "1"}]}},
    ]
    js = node(RUN_INVOICE, cases)
    for c, j in zip(cases, js):
        assert j["warnings"] == [w.to_json() for w in check_invoice(c["uri"], c["invoice"]).warnings], c["uri"]
    assert [w["code"] for w in js[0]["warnings"]] == ["TEXT_BIDI_CONTROL", "TEXT_EMBEDDED_ADDRESS"]


# ---------------------------------------------------------------- LOOKALIKE_ADDRESS and MEMO_SECRET (parity)

RUN_INVOICE_KNOWN = r"""
const INV = require('./web/invoice.js');
const { INVOICE, ERRORS } = require('./web/i18n.js');
const vs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(vs.map(v => {
  const r = INV.checkInvoice(v.uri, v.invoice, v.known);
  r.messages = {};
  for (const lang of ['en', 'ru', 'kk']) r.messages[lang] = r.findings.map(f => INV.render(f, lang, INVOICE, ERRORS));
  return r;
})));
"""


def _link_alone_cases() -> list[dict]:
    import base64

    from zip321.attacks import POISON_COUNTER, SHOP, STRANGER, cases, poisoned_address

    cafe = "utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa"
    cafe_look = "utest179hywevhzr9ne934u27uzfxmkulquw0ygg5pcfffph4zmsszpgm085p7svt7jz7ftrn9ynhqgvlf4j8st4qcr4wnts425nwaxs98hmjt"
    poisoned = poisoned_address(POISON_COUNTER)
    seed12 = "abandon " * 11 + "about"
    shop = {"payments": [{"address": SHOP, "amount": "0.05"}]}

    def link(addr, memo=None, amount=5_000_000):
        return build([Payment(addr, amount, None if memo is None else memo.encode())])

    out = [{"uri": c.uri, "invoice": c.invoice, "known": list(c.known)} for c in cases()]
    memos = [
        seed12, " ".join(["legal", "winner", "thank", "year", "wave", "sausage", "worth", "useful"] * 3),
        "my words: Abandon, abandon; abandon abandon-abandon abandon abandon abandon abandon abandon abandon about!",
        "abandon\u200babandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about",
        "аbandon " * 11 + "about",  # Cyrillic a inside Latin words
        "abandon " * 10 + "about",  # 11 words: not a secret
        base64.b64encode(seed12.encode()).decode(), base64.urlsafe_b64encode(seed12.encode()).decode().rstrip("="),
        seed12.encode().hex(), "  " + seed12.encode().hex().upper() + "\n",
        "secret-extended-key-test1qwerty", "backup zxviewtestsapling1" + "q" * 40,
        "uviewtest1" + "q" * 30, "xprv" + "9" * 104, "5" + "H" * 50,
        "Order 1042: coffee and cake for table five, thank you", "Invoice 7, see https://example.com/receipt",
    ]
    out += [{"uri": link(SHOP, m), "invoice": shop, "known": []} for m in memos]
    out += [
        {"uri": link(poisoned), "invoice": shop, "known": []},
        {"uri": link(cafe_look), "invoice": {"payments": [{"address": cafe, "amount": "0.05"}]}, "known": []},
        {"uri": build([Payment(STRANGER, 4_000_000), Payment(poisoned, 1_000_000)]),
         "invoice": {"payments": [{"address": STRANGER, "amount": "0.05"}]}, "known": [SHOP, "not an address", ""]},
        {"uri": link(STRANGER), "invoice": shop, "known": []},
        {"uri": link(SHOP.upper()), "invoice": shop, "known": [SHOP]},
        {"uri": link(poisoned, seed12), "invoice": {"payments": [{"address": STRANGER, "amount": "0.05"}]}, "known": [SHOP]},
    ]
    return out


@pytest.mark.skipif(not NODE, reason="node not found")
def test_js_link_alone_findings_equal_python():
    from zip321.invoice import check_invoice

    cs = _link_alone_cases()
    results = node(RUN_INVOICE_KNOWN, cs)
    seen = set()
    for c, js in zip(cs, results):
        py = check_invoice(c["uri"], c["invoice"], known=c["known"])
        seen |= {f.code for f in py.findings}
        assert js["ok"] == py.ok, c["uri"]
        assert [{k: f[k] for k in ("code", "ok", "line", "payment", "values")} for f in js["findings"]] == [
            {k: f.to_json()[k] for k in ("code", "ok", "line", "payment", "values")} for f in py.findings
        ], c["uri"]
        for lang in ("en", "ru", "kk"):
            assert js["messages"][lang] == [f.message(lang) for f in py.findings], (c["uri"], lang)
    assert {"LOOKALIKE_ADDRESS", "MEMO_SECRET"} <= seen


@pytest.mark.skipif(not NODE, reason="node not found")
def test_js_memo_secret_and_bip39_list_equal_python():
    from zip321.guard import bip39_words, memo_secret

    texts = [c for c in (
        "abandon " * 11 + "about", "ABANDON " * 12, "zoo " * 12, "abandon " * 11 + "abou", "", "   ",
        "６１６２" * 10, "abandon\u202eabandon " * 6, "secret-extended-key-main1", "SECRET-EXTENDED-KEY-TEST1",
        "x5" + "H" * 50, "5" + "H" * 52, "tprv" + "A" * 100, "zivks1" + "q" * 25, "00" * 12, "QUJD" * 6,
    )]
    got = node("const INV=require('./web/invoice.js');const xs=JSON.parse(require('fs').readFileSync(0,'utf8'));"
               "process.stdout.write(JSON.stringify({s: xs.map(x => INV.memoSecret(x)), w: Array.from(INV.BIP39_WORDS).sort()}))", texts)
    assert got["s"] == [memo_secret(t) for t in texts]
    assert got["w"] == sorted(bip39_words())
