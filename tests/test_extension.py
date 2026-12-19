"""The "ZIP 321 check" browser extension (extension/, built by tools/build_extension.py into dist/)."""

import glob
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from zip321.conformance import load_vectors
from zip321.lint import WARNINGS, lint

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "extension"
ZIP = ROOT / "dist" / "zip321-kit-extension.zip"
DOC = (ROOT / "docs" / "EXTENSION.md").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js not installed")


def _build_module():
    spec = importlib.util.spec_from_file_location("build_extension", ROOT / "tools" / "build_extension.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _build_module()


def node(script: str, payload=None):
    r = subprocess.run([NODE, "-e", script], input=json.dumps(payload).encode(), capture_output=True, cwd=ROOT, timeout=300)
    assert r.returncode == 0, r.stderr.decode()
    return json.loads(r.stdout)


# ---------------------------------------------------------------- build


def test_committed_build_is_current():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_extension.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_build_is_reproducible():
    a, b = B.render(), B.render()
    assert a == b
    za, zb = B.zip_bytes(a), B.zip_bytes(b)
    assert za == zb
    with zipfile.ZipFile(ZIP) as z:
        assert sorted(z.namelist()) == sorted(a)
        for info in z.infolist():
            assert info.date_time == B.ZIP_TIME
            assert z.read(info.filename).decode("utf-8") == a[info.filename]
            assert b"\r\n" not in z.read(info.filename)


def test_parser_files_are_copies_of_web():
    for name in B.FROM_WEB:
        assert (DIST / name).read_text(encoding="utf-8") == (ROOT / "web" / name).read_text(encoding="utf-8").replace("\r\n", "\n"), name


def test_guard_js_is_picked_up_when_present(tmp_path, monkeypatch):
    web = tmp_path / "web"
    shutil.copytree(ROOT / "web", web)
    (web / "guard.js").write_text("/* guard */\n", encoding="utf-8")
    monkeypatch.setattr(B, "WEB", web)
    files = B.render()
    assert files["guard.js"] == "/* guard */\n"
    content = json.loads(re.search(r"const CONTENT_FILES = (\[.*?\]);", files["background.js"]).group(1))
    assert content.index("guard.js") < content.index("content.js") and content[-1] == "content.js"
    assert '<script src="guard.js"></script>' in files["popup.html"]
    monkeypatch.undo()
    if not (ROOT / "web" / "guard.js").exists():
        assert "guard.js" not in B.render()


# ---------------------------------------------------------------- manifest and code rules (Manifest V3)


MANIFEST = json.loads((DIST / "manifest.json").read_text(encoding="utf-8"))


def test_manifest_is_mv3_with_documented_permissions():
    m = MANIFEST
    assert m["manifest_version"] == 3
    assert m["name"] == "ZIP 321 check"
    assert re.fullmatch(r"[0-9]+(\.[0-9]+){0,3}", m["version"])
    assert m["background"] == {"service_worker": "background.js"}
    assert m["action"]["default_popup"] == "popup.html"
    assert sorted(m["permissions"]) == ["activeTab", "contextMenus", "scripting", "storage"]
    assert "host_permissions" not in m
    assert m["optional_host_permissions"] == ["<all_urls>"]
    # default Content-Security-Policy, nothing exposed to pages or other extensions
    for key in ("content_security_policy", "web_accessible_resources", "externally_connectable", "content_scripts", "update_url"):
        assert key not in m, key
    for perm in m["permissions"] + m["optional_host_permissions"]:
        assert f"`{perm}`" in DOC, f"{perm} is not explained in docs/EXTENSION.md"


def test_no_remote_code_and_no_network():
    files = sorted(p for p in DIST.iterdir() if p.is_file())
    for p in files:
        text = p.read_text(encoding="utf-8")
        for bad in ("fetch(", "XMLHttpRequest", "WebSocket", "eval(", "new Function", "sendBeacon", ".innerHTML", "document.write"):
            assert bad not in text, (p.name, bad)
        urls = [u for u in re.findall(r"https?://[^\s\"'<>)]+", text) if not u.startswith("http://www.w3.org/")]
        assert urls == [] or (p.name == "qrcodegen.js" and urls == ["https://www.nayuki.io/page/qr-code-generator-library"]), (p.name, urls)
    html = (DIST / "popup.html").read_text(encoding="utf-8")
    assert re.findall(r'<script src="([^"]+)"', html) and all(re.fullmatch(r"[\w.-]+\.js", s) and (DIST / s).exists()
                                                               for s in re.findall(r'<script src="([^"]+)"', html))
    assert "<script>" not in html and not re.search(r"\son[a-z]+\s*=", html)  # no inline code
    importer = (DIST / "background.js").read_text(encoding="utf-8")
    content = json.loads(re.search(r"const CONTENT_FILES = (\[.*?\]);", importer).group(1))
    assert all((DIST / f).exists() for f in content) and content[-1] == "content.js"


# ---------------------------------------------------------------- the checker itself (Node)


LINT_JS = r"""
const E = require('./dist/extension/lint.js');
const vs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(vs.map((v) => {
  const r = E.lint(v.uri, { network: v.network || null });
  return { errors: r.errors.map((x) => [x.code, x.param, x.detail, x.afterFix]), warnings: r.warnings.map((x) => [x.code, x.param, x.detail]) };
})));
"""


@needs_node
def test_lint_parity_with_python_on_every_vector():
    vectors = load_vectors()["vectors"]
    got = node(LINT_JS, vectors)
    assert len(got) == len(vectors)
    for v, js in zip(vectors, got):
        r = lint(v["uri"], network=v.get("network"))
        py = {"errors": [[f.code, f.param, f.detail, f.after_fix] for f in r.errors], "warnings": [list(w) for w in r.warnings]}
        assert js == py, v["id"]


@needs_node
def test_lint_parity_on_multi_problem_links():
    uris = [
        "zcash:t1Hxw6JqWMnhDK5jRCieg5bFHM2qt7UtQvu?amount=1%2E5&memo=a+b&label=%ZZ",
        "zcash:?amount.1=1&label.1=x&address=t1Hxw6JqWMnhDK5jRCieg5bFHM2qt7UtQvu&amount=1&amount=2",
        "zcash:t1Hxw6JqWMnhDK5jRCieg5bFHM2qt7UtQvv?amount=1.123456789&req-x=1",
        "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?label=C%D0%BEffee&x=1",
    ]
    for net in (None, "main", "test"):
        got = node(LINT_JS, [{"uri": u, "network": net} for u in uris])
        for u, js in zip(uris, got):
            r = lint(u, network=net)
            assert js == {"errors": [[f.code, f.param, f.detail, f.after_fix] for f in r.errors],
                          "warnings": [list(w) for w in r.warnings]}, (u, net)


@needs_node
def test_kit_warning_texts_come_from_python():
    got = node("process.stdout.write(JSON.stringify(require('./dist/extension/kit-warnings.js')))")
    assert got == WARNINGS


@needs_node
def test_every_message_in_three_languages():
    got = node(r"""
const E = require('./dist/extension/lint.js');
const out = { ext: {}, ui: {} };
for (const [k, tr] of Object.entries(E.EXT)) out.ext[k] = ['en', 'ru', 'kk'].map((l) => tr[l] || '');
for (const l of ['en', 'ru', 'kk']) out.ui[l] = Object.keys(E.UI[l]).sort();
process.stdout.write(JSON.stringify(out));
""")
    assert all(all(x) for x in got["ext"].values())
    assert got["ui"]["en"] == got["ui"]["ru"] == got["ui"]["kk"]


@needs_node
def test_amount_written_next_to_the_link():
    got = node(r"""
const E = require('./dist/extension/lint.js');
const cases = ['Pay 1.5 ZEC', 'ZEC 0.25', '1,5 ZEC', '1,000 ZEC', 'ⓩ2', 'Pay 1 ZEC or 2 ZEC', 'Donate', '1.5 BTC', '1,234.5 ZEC'];
process.stdout.write(JSON.stringify(cases.map((c) => { const z = E.amountInText(c); return z === null ? null : z.toString(); })));
""")
    assert got == ["150000000", "25000000", "150000000", "100000000000", "200000000", None, None, None, "123450000000"]


@needs_node
def test_test_page_verdicts_without_a_browser():
    page = (ROOT / "tests" / "data" / "extension-page.html").read_text(encoding="utf-8")
    links = [dict(zip(("id", "expect", "code", "href", "text"), m)) for m in
             re.findall(r'<a id="([^"]+)" data-expect="([^"]+)" data-code="([^"]*)" href="([^"]+)">([^<]+)</a>', page)]
    assert len(links) == 10
    got = node(r"""
const E = require('./dist/extension/lint.js');
const links = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(links.map((l) => { const r = E.assess(l.href.replace(/&amp;/g, '&'), { network: 'main', linkText: l.text });
  return [r.status, r.findings.map((f) => f.code)]; })));
""", links)
    for link, (status, codes) in zip(links, got):
        assert status == link["expect"], link["id"]
        if link["code"]:
            assert link["code"] in codes, link["id"]


# ---------------------------------------------------------------- the real extension in a headless browser


def _browsers():
    found = [os.environ.get("ZIP321_BROWSER")]
    found += sorted(glob.glob(os.path.expanduser("~/AppData/Local/ms-playwright/chromium-*/chrome-win64/chrome.exe")), reverse=True)
    found += sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome")), reverse=True)
    found += [shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser"),
              r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
    return [p for p in found if p and Path(p).exists()]


BROWSERS = _browsers()


@needs_node
@pytest.mark.skipif(not BROWSERS, reason="no Chromium/Chrome/Edge found")
def test_extension_end_to_end_headless():
    r = subprocess.run([NODE, str(ROOT / "tools" / "extension_check.js"), BROWSERS[0]], capture_output=True, text=True,
                       encoding="utf-8", timeout=240)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "FAIL " not in r.stdout and r.stdout.rstrip().endswith("0 FAIL")
