"""Property-based tests (hypothesis): round trips, no crashes, canonical output.

Example counts are bounded so the suite stays fast; set the environment to run the
same properties with many more examples: ZIP321_FUZZ_EXAMPLES=20000 (see
docs/FUZZING.md).
"""

import json
import os
import random
import shutil
import subprocess
from pathlib import Path

import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, assume, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from zip321 import Asset, Payment, PaymentRequest, Zip321Error, build, parse  # noqa: E402
from zip321.conformance import load_vectors  # noqa: E402
from zip321.lint import lint  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = int(os.environ.get("ZIP321_FUZZ_EXAMPLES", "150"))
FAST = settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow])

VECTORS = load_vectors()["vectors"]
VALID_URIS = [v["uri"] for v in VECTORS if v["valid"] and "placeholder-address" not in v.get("tags", ())]
ALL_URIS = [v["uri"] for v in VECTORS]


def _addresses() -> dict[str, list[tuple[str, object]]]:
    """Real addresses from the vectors, grouped by network, with their decoded info."""
    by_net: dict[str, dict[str, object]] = {}
    for uri in VALID_URIS:
        for p in parse(uri).payments:
            by_net.setdefault(p.info.network, {})[p.address] = p.info
    return {net: sorted(d.items()) for net, d in by_net.items()}


ADDRESSES = _addresses()
MAX_ZAT = 21_000_000 * 100_000_000

# ------------------------------------------------------------------ strategies

text_values = st.text(max_size=40)
other_names = st.from_regex(r"\A[a-zA-Z][a-zA-Z0-9+\-]{0,8}\Z").filter(
    lambda k: k.lower() not in ("address", "amount", "memo", "label", "message") and not k.lower().startswith("req-")
)


@st.composite
def payment(draw, network: str) -> Payment:
    address, info = draw(st.sampled_from(ADDRESSES[network]))
    p = Payment(address=address)
    use_asset = info.has_orchard and draw(st.booleans()) and draw(st.booleans())
    if use_asset:
        p.asset = Asset(0, draw(st.integers(0, 2**64 - 1)), draw(st.binary(min_size=66, max_size=66)))
    elif draw(st.booleans()):
        p.amount_zat = draw(st.integers(0, MAX_ZAT))
    if info.can_receive_memo and draw(st.booleans()):
        p.memo = draw(st.binary(max_size=512))
    if draw(st.booleans()):
        p.label = draw(text_values)
    if draw(st.booleans()):
        p.message = draw(text_values)
    # names are case-insensitive, so "Q" and "q" would be a duplicate (build rejects that)
    p.other = draw(st.dictionaries(other_names, st.none() | text_values, max_size=2).filter(
        lambda d: len({k.lower() for k in d}) == len(d)))
    return p


@st.composite
def requests(draw) -> list[Payment]:
    network = draw(st.sampled_from(sorted(ADDRESSES)))
    return draw(st.lists(payment(network), min_size=1, max_size=4))


URI_PIECES = ["zcash:", "?", "&", "=", ".", "%", "%20", "%ZZ", "address", "amount", "memo", "label", "message",
              "req-asset", "req-x", "1", "0", "01", "9999", "10000", "21000000", ".00000001", "YQ", "YQ==", "-_", "+",
              "/", "#", " ", "é", "ZCASH:", "Amount", "zcash://"]
URI_PIECES += sorted({a for net in ADDRESSES.values() for a, _ in net})[:6]
structured_uris = st.lists(st.sampled_from(URI_PIECES), max_size=12).map("".join)


def mutate(rng: random.Random, uri: str) -> str:
    alphabet = "0123456789abcxyzAZ.=&?%:+-_/#~ é"
    for _ in range(rng.randint(1, 3)):
        i = rng.randrange(len(uri) + 1)
        op = rng.randrange(3)
        if op == 0:
            uri = uri[:i] + rng.choice(alphabet) + uri[i:]
        elif op == 1 and uri:
            uri = uri[: max(i - 1, 0)] + uri[i:]
        else:
            uri = uri[:i] + rng.choice(alphabet) + uri[i + 1 :]
    return uri


def semantic(req: PaymentRequest) -> list[dict]:
    """Payments without indices (build renumbers them 0..n-1 in index order)."""
    out = []
    for p in req.payments:
        d = p.to_json()
        d.pop("index")
        d.pop("address_info", None)
        if "other_params" in d:  # keys carry the payment's index as written ("foo.2")
            d["other_params"] = {k.split(".")[0]: v for k, v in d["other_params"].items()}
        out.append(d)
    return out


def payments_of(req: PaymentRequest) -> list[Payment]:
    return [Payment(p.address, p.amount_zat, p.memo, p.label, p.message, p.asset, dict(p.other)) for p in req.payments]


def outcome(uri: str):
    try:
        return parse(uri)
    except Zip321Error as exc:
        assert exc.code and isinstance(exc.detail, str)
        return exc


# ------------------------------------------------------------------ properties


@FAST
@given(requests())
def test_build_parse_round_trip(ps):
    uri = build(ps)
    req = parse(uri)
    assert [p.index for p in req.payments] == list(range(len(ps)))
    for i, (want, got) in enumerate(zip(ps, req.payments)):
        # parse() keeps unknown keys as written, with the payment's index ("foo.2")
        other = {f"{k}.{i}" if i else k: v for k, v in want.other.items()}
        assert (got.address, got.amount_zat, got.memo, got.label, got.message, got.asset, got.other) == (
            want.address, want.amount_zat, want.memo, want.label, want.message, want.asset, other)


@FAST
@given(requests())
def test_build_is_canonical(ps):
    uri = build(ps)
    assert build(payments_of(parse(uri))) == uri


@FAST
@given(st.text(max_size=200))
def test_parse_never_crashes_on_any_text(s):
    outcome(s)
    outcome("zcash:" + s)


@FAST
@given(structured_uris)
def test_parse_never_crashes_on_uri_like_text(s):
    r = outcome(s)
    if isinstance(r, PaymentRequest):
        canon = build(payments_of(r))
        assert semantic(parse(canon)) == semantic(r)
        assert build(payments_of(parse(canon))) == canon


@FAST
@given(st.sampled_from(ALL_URIS), st.integers(0, 2**32))
def test_mutated_vectors(uri, seed):
    m = mutate(random.Random(seed), uri)
    r = outcome(m)
    if isinstance(r, PaymentRequest):
        canon = build(payments_of(r))
        assert semantic(parse(canon)) == semantic(r)
    report = lint(m)
    assert report.ok == isinstance(r, PaymentRequest)
    if not report.ok:
        assert report.errors[0].code == r.code


@FAST
@given(st.sampled_from(VALID_URIS))
def test_accepted_uri_has_one_canonical_form(uri):
    req = parse(uri)
    canon = build(payments_of(req))
    assert semantic(parse(canon)) == semantic(req)
    assert build(payments_of(parse(canon))) == canon


# ------------------------------------------------------------------ Python vs JavaScript

NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_python_and_javascript_agree_on_mutated_vectors():
    rng = random.Random(1604)
    uris = [mutate(rng, rng.choice(ALL_URIS)) for _ in range(max(1500, EXAMPLES))]
    script = r"""
const Z = require('./web/zip321.js');
const us = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(us.map(u => {
  try { return Z.toJSON(Z.parse(u)); }
  catch (e) { if (!(e instanceof Z.Zip321Error)) return { crash: String(e) }; return { ok: false, error: e.code, param: e.param }; }
})));
"""
    r = subprocess.run([NODE, "-e", script], input=json.dumps(uris).encode(), capture_output=True, cwd=ROOT, timeout=120)
    assert r.returncode == 0, r.stderr.decode()
    js = json.loads(r.stdout)
    accepted = 0
    for uri, j in zip(uris, js):
        assert "crash" not in j, (uri, j)
        p = outcome(uri)
        if isinstance(p, Zip321Error):
            assert j == {"ok": False, "error": p.code, "param": p.param}, uri
        else:
            accepted += 1
            want = p.to_json()
            for pay in want["payments"]:
                pay.pop("address_info", None)
            got = {"ok": j["ok"], "payments": [{k: v for k, v in pay.items() if k != "address_info"} for pay in j["payments"]]}
            assert got == want, uri
    assert accepted > 20  # some mutations must still be valid links


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_ten_thousand_links_python_and_javascript_agree():
    """tools/fuzz_js_python.py: seed 321, 10 000 links (about 2 s); ZIP321_FUZZ_LINKS sets another count."""
    import sys

    sys.path.insert(0, str(ROOT / "tools"))
    from fuzz_js_python import run

    rep = run(int(os.environ.get("ZIP321_FUZZ_LINKS", "10000")), 321, NODE)
    assert rep["crashes"] == [] and rep["disagreements"] == []
    assert rep["accepted"] > rep["links"] // 20  # enough accepted links to compare payments and warnings
    assert set(rep["text_warnings"]) == {"TEXT_BIDI_CONTROL", "TEXT_INVISIBLE_CHAR", "TEXT_MIXED_SCRIPT", "TEXT_EMBEDDED_ADDRESS", "LABEL_TOO_LONG"}
    assert rep["require_orchard_flagged"] > 0 and rep["shielded_only_flagged"] > 0
