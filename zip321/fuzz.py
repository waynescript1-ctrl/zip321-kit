"""Differential fuzzing: one generated ZIP 321 corpus through every parser on this machine.

    python -m zip321 fuzz --n 10000 --seed 321 [--json docs/runs/fuzz-<date>.json]

The generator builds links from ZIP 321 pieces with real addresses from the vectors:
duplicate parameters, parameter indexes, percent-encoding, amounts at the limits,
memos on transparent and TEX addresses, unknown ``req-`` parameters, mixed case,
long memos, fragments and other schemes. Each case carries the verdict ZIP 321
requires where the grammar settles it (``expect``), or ``None`` where it does not.

Parsers, all local and offline:

* ``zip321-kit (Python)`` - this package, always;
* ``zip321-kit (web/zip321.js)`` - the page's parser, if ``node`` and ``web/`` are present;
* ``zcash-zip321``, ``@z-labs/zip321``, ``@zcash-app/sdk`` - if installed under
  ``tools/conformance/js/node_modules`` (see docs/CONFORMANCE.md); nothing is downloaded;
* ``zip321 crate 0.11.0 (Rust)`` - the librustzcash reference parser, if
  ``tools/oracles/rust-zip321`` is built (``cargo build --release``);
* ``org.zecdev:zip321 1.0.2 (Kotlin)`` - Zodl Android's parser, if
  ``tools/oracles/kotlin-zip321/build.py`` has been run and ``java`` is on PATH;
* ``zingo-mobile parseZcashURI (TypeScript)`` - Zingo's own link parser, if
  ``node tools/oracles/zingo-mobile/build.js <zingo-mobile checkout>`` has been run. Its
  address check calls zingolib natively in the app; here the same decision runs on this
  kit's address decoder (``tools/oracles/zingo-mobile/stubs/utils.ts``).

A parser that is not built is skipped and named under ``not_run``.

Every disagreement becomes a finding, grouped by generator class and outcome, with the
shortest link of the group, what each parser returned for it, and why it matters for a
payer: ``wrong_amount``, ``wrong_recipient``, ``accepted_invalid``, ``wrong_memo``,
``wrong_text``, ``rejected_valid`` or ``crash``. Same seed and same parsers, same file.
"""

from __future__ import annotations

import base64
import collections
import json
import os
import random
import shutil
import subprocess
from pathlib import Path

from .cli import adapter_output

ROOT = Path(__file__).resolve().parents[1]
JS_DIR = ROOT / "tools" / "conformance" / "js"
WEB_JS = ROOT / "web" / "zip321.js"
ORACLES = ROOT / "tools" / "oracles"
RUST = "zip321 crate 0.11.0 (Rust)"
KOTLIN = "org.zecdev:zip321 1.0.2 (Kotlin)"
ZINGO_DIR = ORACLES / "zingo-mobile"


def _zingo_name() -> str:
    try:
        v = json.loads((ZINGO_DIR / "build" / "source.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        v = "?"
    return f"zingo-mobile {v} parseZcashURI (TypeScript)"

PYTHON = "zip321-kit (Python)"
FIELDS = ("address", "amount_zat", "memo_hex", "label", "message")

# Real addresses (from zip321/vectors), by kind; the generator only ever uses these.
ADDR = dict.fromkeys(("t1", "t3", "tm", "zs", "u", "tex", "ztest", "textest"))


def _load_addresses() -> dict[str, str]:
    from .conformance import load_vectors
    from .uri import Zip321Error, parse

    want = {("sapling", "main"): "zs", ("unified", "main"): "u", ("tex", "main"): "tex",
            ("sapling", "test"): "ztest", ("tex", "test"): "textest", ("p2pkh", "main"): "t1",
            ("p2sh", "main"): "t3", ("p2pkh", "test"): "tm"}
    out = dict(ADDR)
    for v in load_vectors()["vectors"]:
        try:
            req = parse(v["uri"])
        except Zip321Error:
            continue
        for p in req.payments:
            key = want.get((p.info.kind, p.info.network)) if p.info else None
            if key and out.get(key) is None:
                out[key] = p.address
    return out


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


# --------------------------------------------------------------------------- generator
# Each maker returns (class, uri, expect) with expect True (ZIP 321 requires acceptance),
# False (requires rejection) or None (the grammar does not settle it, or parsers may differ
# on network/address policy).

def rand_amount(r: random.Random) -> str:
    """A valid ZIP 321 amount: up to 8 decimals, at most 21 000 000 ZEC."""
    zat = r.choice([r.randrange(1, 10**8), r.randrange(10**8, 10**11), r.randrange(1, 21 * 10**14 + 1)])
    whole, frac = divmod(zat, 10**8)
    return f"{whole}.{frac:08d}".rstrip("0").rstrip(".") if frac else str(whole)


def _makers(A: dict[str, str]):
    shielded = [A["zs"], A["u"]]
    transparent = [A["t1"], A["t3"]]
    anyaddr = shielded + transparent + [A["tex"]]

    def amount_pair(r):
        if r.random() < 0.5:
            return r.choice([("1", "99"), ("0.001", "1"), ("99", "1"), ("0.5", "500"), ("1", "0.00000001")])
        a = rand_amount(r)
        b = rand_amount(r)
        return (a, b) if a != b else (a, a + "1")

    def dup_amount(r):
        a, b = amount_pair(r)
        addr = r.choice(anyaddr)
        form = r.randrange(4)
        if form == 0:
            return "duplicate amount", f"zcash:{addr}?amount={a}&amount={b}", False
        if form == 1:
            return "duplicate amount", f"zcash:?address={addr}&amount={a}&amount={b}", False
        if form == 2:
            return "duplicate amount", f"zcash:{addr}?amount={a}&label=Shop&amount={b}", False
        return ("duplicate amount", f"zcash:?address={A['t1']}&amount={a}&address.1={addr}"
                f"&amount.1={a}&amount.1={b}", False)

    def dup_other(r):
        addr = r.choice(shielded)
        form = r.randrange(5)
        if form == 0:
            return "duplicate address", f"zcash:{addr}?address={r.choice(anyaddr)}&amount={rand_amount(r)}", False
        if form == 1:
            return "duplicate address", f"zcash:?address={addr}&address={r.choice(anyaddr)}&amount={rand_amount(r)}", False
        if form == 2:
            return "duplicate memo", f"zcash:{addr}?amount={rand_amount(r)}&memo={_b64(b'Order 1')}&memo={_b64(b'Order 2')}", False
        if form == 3:
            return "duplicate label", f"zcash:{addr}?amount={rand_amount(r)}&label=Shop&label=Other", False
        return "duplicate unknown param", f"zcash:{addr}?amount={rand_amount(r)}&foo=1&foo=2", False

    def case_dup(r):
        a, b = amount_pair(r)
        name = r.choice(["AMOUNT", "Amount", "amounT"])
        addr = r.choice(anyaddr)
        if r.random() < 0.5:
            return "case variant of amount", f"zcash:{addr}?amount={a}&{name}={b}", None
        return "case variant of amount", f"zcash:{addr}?{name}={b}", None

    def index(r):
        a = r.choice(shielded)
        form = r.randrange(8)
        if form == 0:
            return "param index .0", f"zcash:?address.0={a}&amount.0=1", False
        if form == 1:
            return "param index leading zero", f"zcash:?address={A['t1']}&amount={rand_amount(r)}&address.01={a}&amount.01=2", False
        if form == 2:
            return "param index 5 digits", f"zcash:?address={A['t1']}&amount={rand_amount(r)}&address.10000={a}&amount.10000=2", False
        if form == 3:
            return "param index 9999", f"zcash:?address={A['t1']}&amount={rand_amount(r)}&address.9999={a}&amount.9999=2", True
        if form == 4:
            return "amount without address", f"zcash:?address={A['t1']}&amount={rand_amount(r)}&amount.2=5", False
        if form == 5:
            return "index gap", f"zcash:?address={A['t1']}&amount={rand_amount(r)}&address.7={a}&amount.7=2", True
        if form == 6:
            return "path address plus index 1", f"zcash:{A['t1']}?amount={rand_amount(r)}&address.1={a}&amount.1=2", True
        return "non-digit index", f"zcash:?address={A['t1']}&amount={rand_amount(r)}&address.a={a}&amount.a=2", False

    def percent(r):
        a = r.choice(anyaddr)
        form = r.randrange(9)
        if form == 0:
            return "percent in amount", f"zcash:{a}?amount=1%30", False
        if form == 1:
            return "percent in param name", f"zcash:{a}?%61mount=1", False
        if form == 2:
            return "percent in address", f"zcash:?address={a[:-1]}%{ord(a[-1]):02X}&amount={rand_amount(r)}", False
        if form == 3:
            return "percent in memo", f"zcash:{A['zs']}?amount={rand_amount(r)}&memo=T3JkZXI%3D", False
        if form == 4:
            return "invalid UTF-8 label", f"zcash:{a}?amount={rand_amount(r)}&label=%FF", None
        if form == 5:
            return "truncated percent escape", f"zcash:{a}?amount={rand_amount(r)}&label=Shop%2", False
        if form == 6:
            return "lower-case escape", f"zcash:{a}?amount={rand_amount(r)}&message=Thank%20you%2c%20Shop", True
        if form == 7:
            return "encoded ampersand in label", f"zcash:{a}?amount={rand_amount(r)}&label=A%26amount%3D99", True
        return "raw space in label", f"zcash:{a}?amount={rand_amount(r)}&label=Coffee shop", False

    def amounts(r):
        a = r.choice(anyaddr)
        value, ok = r.choice([
            ("0", None), ("0.00000001", True), ("21000000", True), ("21000000.00000000", True),
            ("20999999.99999999", True), ("0001", True), ("1.10000000", True),
            ("21000000.00000001", False), ("21000001", False), ("0.000000001", False), ("1.", False),
            (".5", False), ("-1", False), ("+1", False), ("1e3", False), ("1,5", False), ("", False),
            ("1 ", False), ("0x10", False), ("99999999999999999999", False), ("1.000000000", False),
        ])
        return "amount boundary", f"zcash:{a}?amount={value}", ok

    def memo_rules(r):
        form = r.randrange(7)
        memo = _b64(r.choice([b"Order 42", b"\x00\x01\xff", b"x" * 20]))
        if form == 0:
            return "memo on transparent", f"zcash:{r.choice(transparent)}?amount={rand_amount(r)}&memo={memo}", False
        if form == 1:
            return "memo on TEX", f"zcash:{A['tex']}?amount={rand_amount(r)}&memo={memo}", False
        if form == 2:
            return "memo on TEX (testnet)", f"zcash:{A['textest']}?amount={rand_amount(r)}&memo={memo}", False
        if form == 3:
            return "memo 512 bytes", f"zcash:{r.choice(shielded)}?amount={rand_amount(r)}&memo={_b64(bytes([r.randrange(256)]) * 512)}", True
        if form == 4:
            return "memo 513 bytes", f"zcash:{r.choice(shielded)}?amount={rand_amount(r)}&memo={_b64(b'm' * 513)}", False
        if form == 5:
            return "memo with padding", f"zcash:{r.choice(shielded)}?amount={rand_amount(r)}&memo=T3JkZXI=", False
        return "memo standard base64", f"zcash:{r.choice(shielded)}?amount={rand_amount(r)}&memo=" + base64.b64encode(b"\xfb\xff\xfe").decode(), False

    def req_params(r):
        a = r.choice(anyaddr)
        form = r.randrange(5)
        if form == 0:
            return "unknown req- param", f"zcash:{a}?amount={rand_amount(r)}&req-expiry=1700000000", False
        if form == 1:
            return "unknown req- param on payment 1", f"zcash:?address={A['t1']}&amount={rand_amount(r)}&address.1={a}&amount.1=1&req-foo.1=x", False
        if form == 2:
            return "unknown optional param", f"zcash:{a}?amount={rand_amount(r)}&order=42", True
        if form == 3:
            return "valueless unknown param", f"zcash:{a}?amount={rand_amount(r)}&flag", True
        return "invalid param name", f"zcash:{a}?amount={rand_amount(r)}&_x=1", False

    def case_and_form(r):
        form = r.randrange(9)
        if form == 0:
            return "upper-case scheme", f"ZCASH:{A['t1']}?amount={rand_amount(r)}", None
        if form == 1:
            return "upper-case shielded address", f"zcash:{A['zs'].upper()}?amount={rand_amount(r)}", None
        if form == 2:
            a = A["zs"]
            return "mixed-case shielded address", f"zcash:{a[:10]}{a[10:].upper()}?amount={rand_amount(r)}", False
        if form == 3:
            return "fragment", f"zcash:{r.choice(anyaddr)}?amount=1#amount=99", None
        if form == 4:
            return "double slash", f"zcash://{r.choice(anyaddr)}?amount={rand_amount(r)}", None
        if form == 5:
            return "empty request", r.choice(["zcash:", "zcash:?"]), False
        if form == 6:
            return "other scheme", f"bitcoin:{A['t1']}?amount={rand_amount(r)}", False
        if form == 7:
            return "mixed networks", f"zcash:?address={A['t1']}&amount={rand_amount(r)}&address.1={A['ztest']}&amount.1=1", False
        return "address with trailing slash", f"zcash:{A['t1']}/?amount={rand_amount(r)}", None

    def valid(r):
        n = r.randint(1, 3)
        parts = []
        for i in range(n):
            s = "" if i == 0 else f".{i}"
            a = r.choice(anyaddr)
            parts.append(f"address{s}={a}")
            parts.append(f"amount{s}={r.choice(['1', '0.5', '0.00010000', rand_amount(r)])}")
            if a in shielded and r.random() < 0.5:
                parts.append(f"memo{s}={_b64(r.randbytes(r.randint(0, 512)))}")
            if r.random() < 0.4:
                parts.append(f"label{s}=" + r.choice(["Shop", "Coffee%20shop", "%D0%9A%D0%BE%D1%84%D0%B5"]))
            if r.random() < 0.3:
                parts.append(f"message{s}=" + r.choice(["Order%2042", "Thank%20you"]))
        r.shuffle(parts)
        return "valid multi-payment" if n > 1 else "valid single payment", "zcash:?" + "&".join(parts), True

    return [(dup_amount, 3), (dup_other, 2), (case_dup, 1), (index, 2), (percent, 2),
            (amounts, 2), (memo_rules, 2), (req_params, 1), (case_and_form, 1), (valid, 2)]


def generate(n: int, seed: int) -> list[dict]:
    """``n`` cases, deterministic for a seed: [{"class", "uri", "expect"}]."""
    A = _load_addresses()
    makers = _makers(A)
    pool = [m for m, w in makers for _ in range(w)]
    r = random.Random(seed)
    out = []
    for _ in range(n):
        cls, uri, expect = r.choice(pool)(r)
        out.append({"class": cls, "uri": uri, "expect": expect})
    return out


# --------------------------------------------------------------------------- parsers
NODE_BATCH = r"""
const fs = require('fs');
const path = require('path');
const { createRequire } = require('module');
const { pathToFileURL } = require('url');
const [webJs, jsDir] = process.argv.slice(1);
const uris = JSON.parse(fs.readFileSync(0, 'utf8'));
const hex = (b) => Buffer.from(b).toString('hex');
const str = (x) => (x === undefined || x === null ? null : String(x));

function entry(jsDir, name) {
  const dir = path.join(jsDir, 'node_modules', ...name.split('/'));
  const pkg = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8'));
  let e = pkg.exports;
  if (e && typeof e === 'object' && '.' in e) e = e['.'];
  while (e && typeof e === 'object') e = e.import ?? e.default ?? e.node ?? e.require ?? null;
  return path.join(dir, e || pkg.module || pkg.main || 'index.js');
}

async function load(req, jsDir, name, sub) {
  try { return req(sub || name); } catch (e) {
    try { return await import(pathToFileURL(sub ? req.resolve(sub) : entry(jsDir, name)).href); } catch (e2) { return null; }
  }
}

(async () => {
  const parsers = {};
  if (webJs && fs.existsSync(webJs)) {
    const Z = require(webJs);
    parsers['zip321-kit (web/zip321.js)'] = (u) => {
      try { const out = Z.toJSON(Z.parse(u)); return { ok: true, payments: out.payments }; }
      catch (e) { if (!(e instanceof Z.Zip321Error)) throw e; return { ok: false, error: e.code }; }
    };
  }
  if (jsDir && fs.existsSync(path.join(jsDir, 'node_modules'))) {
    const req = createRequire(path.join(jsDir, 'package.json'));
    const zz = await load(req, jsDir, 'zcash-zip321');
    if (zz && zz.parsePaymentRequest) {
      parsers['zcash-zip321 0.1.1 (npm)'] = (u) => {
        try {
          const r = zz.parsePaymentRequest(u, { validateAddresses: true });
          return { ok: true, payments: r.payments.map((p) => ({ index: p.index, address: p.address,
            amount_zat: p.amount === undefined ? null : p.amount.toString(), memo_hex: p.memo === undefined ? null : hex(p.memo),
            label: p.label ?? null, message: p.message ?? null })) };
        } catch (e) { if (!(e instanceof zz.ZIP321Error)) throw e; return { ok: false, error: e.code }; }
      };
    }
    const zl = await load(req, jsDir, '@z-labs/zip321');
    if (zl && zl.parsePaymentUri) {
      parsers['@z-labs/zip321 0.1.1 (npm)'] = (u) => {
        try {
          const r = zl.parsePaymentUri(u);
          return { ok: true, payments: r.payments.map((p) => ({ index: p.index, address: p.address ?? null,
            amount_zat: p.amountZats === undefined ? null : p.amountZats.toString(),
            memo_hex: p.memo === undefined ? null : hex(zl.base64UrlDecode(p.memo)),
            label: p.label ?? null, message: p.message ?? null })) };
        } catch (e) { return { ok: false, error: String(e && e.name || 'Error') }; }
      };
    }
    const cz = await load(req, jsDir, '@zcash-app/sdk', '@zcash-app/sdk/dist/payment.js');
    if (cz && cz.parsePaymentRequest) {
      parsers['@zcash-app/sdk 0.1.0-alpha.12 (npm)'] = (u) => {
        try {
          const r = cz.parsePaymentRequest(u);
          return { ok: true, payments: [{ index: 0, address: r.to, amount_zat: r.value === undefined ? null : r.value.toString(),
            memo_hex: r.memo === undefined ? null : Buffer.from(r.memo, 'utf8').toString('hex'), label: r.label ?? null }] };
        } catch (e) { return { ok: false, error: e && e.code ? String(e.code) : 'THROWN' }; }
      };
    }
  }
  const out = {};
  for (const [name, fn] of Object.entries(parsers)) {
    out[name] = uris.map((u) => { try { return fn(u); } catch (e) { return { crash: String(e && e.message || e).slice(0, 200) }; } });
  }
  process.stdout.write(JSON.stringify(out));
})();
"""

# Fields a parser does not report are not compared.
NPM_PARSERS = ("zcash-zip321 0.1.1 (npm)", "@z-labs/zip321 0.1.1 (npm)",
               "@zcash-app/sdk 0.1.0-alpha.12 (npm)")
NOT_REPORTED = {"@zcash-app/sdk 0.1.0-alpha.12 (npm)": {"message"}}
# Parsers that return a list without the payment indexes of the link: their payments are
# compared with the reference's as a set (by address, amount, memo, label, message).
UNINDEXED = {KOTLIN}


def run_python(uris: list[str]) -> list[dict]:
    out = []
    for u in uris:
        try:
            r = adapter_output(u)
        except Exception as exc:  # a crash is a finding, not a reason to stop
            out.append({"crash": f"{type(exc).__name__}: {exc}"[:200]})
            continue
        out.append({"ok": True, "payments": r["payments"]} if r["ok"] else {"ok": False, "error": r["error"]})
    return out


def run_node(uris: list[str], node: str | None = None, js_dir: str | None = None) -> dict[str, list[dict]]:
    node = shutil.which(node or "node")
    if not node:
        return {}
    web = str(WEB_JS) if WEB_JS.exists() else ""
    jd = Path(js_dir or os.environ.get("ZIP321_JS_PARSERS") or JS_DIR)
    js = str(jd.resolve()) if (jd / "node_modules").exists() else ""
    if not web and not js:
        return {}
    r = subprocess.run([node, "-e", NODE_BATCH, web, js], input=json.dumps(uris).encode(),
                       capture_output=True, cwd=ROOT, timeout=900)
    if r.returncode != 0:
        raise RuntimeError("node batch failed: " + r.stderr.decode(errors="replace")[-400:])
    return json.loads(r.stdout)


def _rust_cmd() -> list[str] | None:
    if os.environ.get("ZIP321_RUST_ORACLE"):
        return [os.environ["ZIP321_RUST_ORACLE"]]
    rel = ORACLES / "rust-zip321" / "target" / "release"
    for exe in (rel / "zip321-oracle.exe", rel / "zip321-oracle"):
        if exe.is_file() and (os.name != "nt" or exe.suffix == ".exe"):
            return [str(exe)]
    return None


def _kotlin_cmd() -> list[str] | None:
    build = ORACLES / "kotlin-zip321" / "build"
    java = shutil.which(os.environ.get("JAVA", "java"))
    if not java or not (build / "zecdev-oracle.jar").is_file():
        return None
    cp = os.pathsep.join([str(build / "zecdev-oracle.jar"), str(build / "libs" / "*")])
    return [java, "-cp", cp, "zip321kit.zecdevoracle.BatchKt"]


def _run_lines(cmd: list[str], uris: list[str]) -> list[dict]:
    """One URI per line in, one JSON line per URI out."""
    r = subprocess.run(cmd, input=("\n".join(uris) + "\n").encode("utf-8"), capture_output=True, timeout=900)
    rows = [json.loads(x) for x in r.stdout.decode("utf-8").splitlines() if x.strip()]
    if r.returncode != 0 or len(rows) != len(uris):
        raise RuntimeError(f"{cmd[0]}: exit {r.returncode}, {len(rows)} of {len(uris)} answers: "
                           + r.stderr.decode(errors="replace")[-400:])
    return rows


def run_zingo(uris: list[str], node: str | None = None) -> list[dict] | None:
    """Zingo Mobile's parseZcashURI on every link, or None if it is not built."""
    node = shutil.which(node or "node")
    if not node or not (ZINGO_DIR / "build" / "zingo-uri.cjs").is_file() or not WEB_JS.exists():
        return None
    r = subprocess.run([node, str(ZINGO_DIR / "batch.js"), str(WEB_JS)], input=json.dumps(uris).encode(),
                       capture_output=True, cwd=ROOT, timeout=900)
    rows = json.loads(r.stdout) if r.returncode == 0 else []
    if len(rows) != len(uris):
        raise RuntimeError("zingo batch failed: " + r.stderr.decode(errors="replace")[-400:])
    return rows


def run_oracles(uris: list[str], node: str | None = None) -> tuple[dict[str, list[dict]], list[str]]:
    """The reference parsers that are built: ({name: rows}, [what was skipped and why])."""
    out, skipped = {}, []
    for name, cmd, how in ((RUST, _rust_cmd(), "cargo build --release in tools/oracles/rust-zip321"),
                           (KOTLIN, _kotlin_cmd(), "python tools/oracles/kotlin-zip321/build.py, and java on PATH")):
        if cmd is None:
            skipped.append(f"{name}: not built ({how})")
            continue
        out[name] = _run_lines(cmd, uris)
    rows = run_zingo(uris, node)
    if rows is None:
        skipped.append("zingo-mobile parseZcashURI (TypeScript): not built "
                       "(node tools/oracles/zingo-mobile/build.js <zingo-mobile checkout>, and node on PATH)")
    else:
        out[_zingo_name()] = rows
    return out, skipped


# --------------------------------------------------------------------------- comparison
IMPACT_ORDER = ("wrong_amount", "wrong_recipient", "accepted_invalid", "wrong_memo", "wrong_text",
                "crash", "rejected_valid", "verdict_split")
WHY = {
    "wrong_amount": "parsers accept the same link and ask for different amounts: the payer is charged what the parser chose",
    "wrong_recipient": "parsers accept the same link and pay different addresses or a different number of payments",
    "accepted_invalid": "ZIP 321 requires this link to be rejected; a parser that accepts it lets a malformed or forged request reach the send screen",
    "wrong_memo": "the memo differs: an exchange or shop that matches deposits by memo credits the wrong order or nobody",
    "wrong_text": "label or message differs: the payer sees a different description than another wallet shows",
    "crash": "the parser threw an unexpected error instead of a verdict",
    "rejected_valid": "ZIP 321 allows this link; a parser that rejects it fails a payment a merchant asked for",
    "verdict_split": "ZIP 321 does not settle this case, and the parsers disagree on whether to accept it",
}


def _norm_addr(a):
    if a is None:
        return None
    return a if a[:2] in ("t1", "t3", "tm", "t2") else a.lower()


def _same_memo(ra: dict, a: dict, rb: dict, b: dict) -> bool:
    x, y = a.get("memo_hex"), b.get("memo_hex")
    if (ra.get("memo_padded") or rb.get("memo_padded")) and x is not None and y is not None:
        strip = lambda h: bytes.fromhex(h).rstrip(b"\0")  # noqa: E731
        return strip(x) == strip(y)
    return x == y


def _payments(res: dict) -> list[dict]:
    return sorted(res.get("payments") or [], key=lambda p: p.get("index") or 0)


def _impacts(case: dict, results: dict[str, dict]) -> list[tuple[str, str]]:
    """[(impact, parser)] for one case. Accepting parsers are compared field by field."""
    found = []
    expect = case["expect"]
    for name, res in results.items():
        if "crash" in res:
            found.append(("crash", name))
        elif expect is False and res["ok"]:
            found.append(("accepted_invalid", name))
        elif expect is True and not res["ok"]:
            found.append(("rejected_valid", name))
    accepting = {k: v for k, v in results.items() if v.get("ok")}
    verdicts = {bool(v.get("ok")) for v in results.values() if "crash" not in v}
    if expect is None and len(verdicts) > 1:
        found.append(("verdict_split", "accept: " + ", ".join(sorted(accepting))))
    if len(accepting) > 1:
        ref_name = PYTHON if PYTHON in accepting else sorted(accepting)[0]
        ref_sorted = _payments(accepting[ref_name])
        for name, res in accepting.items():
            if name == ref_name:
                continue
            ref = ref_sorted
            mine = _payments(res)
            skip = NOT_REPORTED.get(name, set())
            if name in UNINDEXED:
                key = lambda p: tuple(str(p.get(f)) for f in FIELDS)  # noqa: E731
                ref, mine = sorted(ref, key=key), sorted(mine, key=key)
            if len(mine) != len(ref):
                found.append(("wrong_recipient", name))
                continue
            for a, b in zip(ref, mine):
                if _norm_addr(a.get("address")) != _norm_addr(b.get("address")):
                    found.append(("wrong_recipient", name))
                elif (a.get("amount_zat") or None) != (b.get("amount_zat") or None):
                    found.append(("wrong_amount", name))
                elif not _same_memo(accepting[ref_name], a, res, b):
                    found.append(("wrong_memo", name))
                elif any(a.get(f) != b.get(f) for f in ("label", "message") if f not in skip):
                    found.append(("wrong_text", name))
                else:
                    continue
                break
    return found


def _brief(res: dict) -> dict:
    if "crash" in res:
        return {"crash": res["crash"]}
    if not res["ok"]:
        return {"verdict": "reject", "error": res.get("error")}
    return {"verdict": "accept", "payments": [
        {k: p.get(k) for k in ("index",) + FIELDS if p.get(k) is not None} for p in _payments(res)]}


def run(n: int = 10_000, seed: int = 321, node: str | None = None, js_dir: str | None = None,
        oracles: bool = True) -> dict:
    cases = generate(n, seed)
    uris = [c["uri"] for c in cases]
    distinct = list(dict.fromkeys(uris))
    per = {PYTHON: dict(zip(distinct, run_python(distinct)))}
    for name, rows in run_node(distinct, node, js_dir).items():
        per[name] = dict(zip(distinct, rows))
    skipped = []
    if oracles:
        rows_by, skipped = run_oracles(distinct, node)
        for name, rows in rows_by.items():
            per[name] = dict(zip(distinct, rows))
    else:
        skipped = [f"{RUST}, {KOTLIN}, zingo-mobile: oracles switched off"]
    parsers = list(per)

    groups: dict[tuple, list] = collections.defaultdict(list)
    by_case = {}
    for c in cases:
        if c["uri"] in by_case:
            continue
        results = {p: per[p][c["uri"]] for p in parsers}
        imp = _impacts(c, results)
        by_case[c["uri"]] = imp
        for impact, parser in imp:
            groups[(impact, c["class"], parser)].append(c)

    stats = {p: {"accept": 0, "reject": 0, "crash": 0} for p in parsers}
    for u in distinct:
        for p in parsers:
            r = per[p][u]
            stats[p]["crash" if "crash" in r else "accept" if r["ok"] else "reject"] += 1

    findings = []
    for (impact, cls, parser), items in groups.items():
        uniq = list({c["uri"]: c for c in items}.values())
        mini = min(uniq, key=lambda c: (len(c["uri"]), c["uri"]))
        findings.append({
            "impact": impact, "class": cls, "parser": parser, "cases": len(uniq),
            "kit_at_fault": parser.startswith("zip321-kit"),
            "expect": {True: "accept", False: "reject", None: "not settled by ZIP 321"}[mini["expect"]],
            "minimal": mini["uri"], "why": WHY[impact],
            "results": {p: _brief(per[p][mini["uri"]]) for p in parsers},
        })
    findings.sort(key=lambda f: (IMPACT_ORDER.index(f["impact"]), f["parser"], f["class"]))
    for i, f in enumerate(findings, 1):
        f["id"] = f"F{i:02d}"

    disagree = sum(1 for u in distinct if len({json.dumps(_brief(per[p][u]).get("verdict")) for p in parsers}) > 1
                   or any(i[0] in ("wrong_amount", "wrong_recipient", "wrong_memo", "wrong_text") for i in by_case[u]))
    ours = {i[1] for u in distinct for i in by_case[u] if i[1].startswith("zip321-kit")}
    return {
        "seed": seed, "n": n, "distinct": len(distinct), "parsers": parsers,
        "classes": dict(sorted(collections.Counter(c["class"] for c in cases).items())),
        "per_parser": stats, "cases_with_disagreement": disagree,
        "findings_by_impact": dict(collections.Counter(f["impact"] for f in findings)),
        "kit_findings": sorted(ours),
        "findings": findings,
        "not_run": ([] if any(".js" in p for p in parsers)
                    else ["JavaScript parsers (node not found)"])
        + [f"{n} (tools/conformance/js/node_modules not installed, see docs/CONFORMANCE.md)"
           for n in NPM_PARSERS if n not in parsers]
        + skipped
        + ["Unstoppable Wallet AddressUriParser: one URI per JVM start only; its vector results are in "
           "tools/conformance/results"],
    }


def summary(rep: dict) -> str:
    lines = [f"fuzz: {rep['n']} cases ({rep['distinct']} distinct), seed {rep['seed']}, {len(rep['parsers'])} parsers"]
    lines.append("ran: " + "; ".join(rep["parsers"]))
    for p, s in rep["per_parser"].items():
        lines.append(f"  {p:38} accept {s['accept']:5}  reject {s['reject']:5}  crash {s['crash']}")
    lines.append(f"cases where parsers disagree: {rep['cases_with_disagreement']}")
    lines.append(f"findings: {len(rep['findings'])} ("
                 + ", ".join(f"{k} {v}" for k, v in rep["findings_by_impact"].items()) + ")")
    lines.append("zip321-kit findings: " + (", ".join(rep["kit_findings"]) or "none"))
    for f in rep["findings"]:
        if (f["impact"] in ("wrong_amount", "wrong_recipient", "accepted_invalid", "crash")
                or f["parser"].startswith("zip321-kit") or f["parser"] == RUST):
            lines.append(f"  {f['id']} {f['impact']:16} {f['parser']:36} {f['class']} x{f['cases']}: {f['minimal'][:90]}")
    for x in rep["not_run"]:
        lines.append("not run: " + x)
    return "\n".join(lines)


def main(args) -> int:
    rep = run(args.n, args.seed, getattr(args, "node", None), getattr(args, "js_dir", None))
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(summary(rep))
    if args.json:
        print(f"wrote {args.json}")
    return 1 if rep["kit_findings"] else 0
