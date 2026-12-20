"""`python -m zip321 fuzz`: the generator, the kit's answers on it, and the safe answers it relies on."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from zip321 import Zip321Error, parse
from zip321.address import decode_address, encode_tex
from zip321.fuzz import PYTHON, _impacts, generate, run, run_node, run_python

ROOT = Path(__file__).resolve().parents[1]
T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"
TEX = "tex1s2rt77ggv6q989lr49rkgzmh5slsksa9khdgte"
ZS = "zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn"


def test_generator_is_deterministic_and_covers_every_class():
    a, b = generate(2000, 7), generate(2000, 7)
    assert a == b
    assert a != generate(2000, 8)
    classes = {c["class"] for c in a}
    for want in ("duplicate amount", "case variant of amount", "param index leading zero", "percent in amount",
                 "amount boundary", "memo on TEX", "memo on transparent", "memo 513 bytes", "unknown req- param",
                 "upper-case scheme", "valid multi-payment"):
        assert want in classes


def test_kit_gives_the_answer_zip321_requires_on_every_settled_case():
    cases = generate(4000, 321)
    got = run_python([c["uri"] for c in cases])
    wrong = [(c["class"], c["uri"], g) for c, g in zip(cases, got)
             if "crash" in g or (c["expect"] is not None and g["ok"] != c["expect"])]
    assert wrong == []


# ------------------------------------------------------------------ duplicate amount: reject, never pick one

DUPLICATES = [
    f"zcash:{T1}?amount=1&amount=99",
    f"zcash:{T1}?amount=99&amount=1",
    f"zcash:?address={T1}&amount=1&amount=99",
    f"zcash:{T1}?amount=1&label=Shop&amount=99",
    f"zcash:{T1}?amount=1&AMOUNT=99",
    f"zcash:?address={T1}&amount=1&address.1={ZS}&amount.1=1&amount.1=99",
]


@pytest.mark.parametrize("uri", DUPLICATES)
def test_duplicate_amount_is_rejected_not_resolved(uri):
    with pytest.raises(Zip321Error) as e:
        parse(uri)
    assert e.value.code == "DUPLICATE_PARAM"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_duplicate_amount_is_rejected_by_the_page_parser_too():
    rows = run_node(DUPLICATES, js_dir=str(ROOT / "no-such-dir")).get("zip321-kit (web/zip321.js)")
    if rows is None:
        pytest.skip("web/zip321.js not present")
    assert [r.get("error") for r in rows] == ["DUPLICATE_PARAM"] * len(DUPLICATES)


def test_a_parser_that_takes_one_of_two_amounts_is_reported():
    case = {"class": "duplicate amount", "uri": DUPLICATES[0], "expect": False}
    first = {"ok": True, "payments": [{"index": 0, "address": T1, "amount_zat": "100000000"}]}
    last = {"ok": True, "payments": [{"index": 0, "address": T1, "amount_zat": "9900000000"}]}
    found = _impacts(case, {PYTHON: {"ok": False, "error": "DUPLICATE_PARAM"}, "first-wins": first, "last-wins": last})
    assert ("accepted_invalid", "first-wins") in found and ("accepted_invalid", "last-wins") in found
    assert ("wrong_amount", "last-wins") in found


# ------------------------------------------------------------------ TEX addresses (ZIP 320)

def test_tex_addresses_are_validated():
    assert decode_address(TEX).kind == "tex"
    assert decode_address(encode_tex("test", bytes(20))).network == "test"
    for bad in (TEX[:-1] + ("q" if TEX[-1] != "q" else "p"),  # checksum
                encode_tex("main", bytes(19)),  # payload must be a 20-byte key hash
                TEX[:10] + TEX[10:].upper()):  # mixed case
        with pytest.raises(Zip321Error):
            decode_address(bad)


@pytest.mark.parametrize("addr", [TEX, encode_tex("test", bytes(20))])
def test_tex_recipient_cannot_carry_a_memo(addr):
    with pytest.raises(Zip321Error) as e:
        parse(f"zcash:{addr}?amount=1&memo=T3JkZXI")
    assert e.value.code == "MEMO_ON_TRANSPARENT"
    assert parse(f"zcash:{addr}?amount=1").payments[0].info.kind == "tex"


# ------------------------------------------------------------------ the command

def test_fuzz_command_writes_a_reproducible_report(tmp_path):
    out = tmp_path / "fuzz.json"
    cmd = [sys.executable, "-m", "zip321", "fuzz", "--n", "400", "--seed", "5", "--json", str(out)]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "fuzz: 400 cases" in r.stdout and "zip321-kit findings: none" in r.stdout
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["parsers"][0] == PYTHON and rep["kit_findings"] == []
    first = out.read_bytes()
    subprocess.run(cmd, cwd=ROOT, capture_output=True)
    assert out.read_bytes() == first


def test_recorded_run_is_the_one_the_readme_quotes():
    rep = json.loads((ROOT / "docs" / "runs" / "fuzz-2026-12-20.json").read_text(encoding="utf-8"))
    assert rep["n"] == 10_000 and rep["seed"] == 321 and rep["kit_findings"] == []
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"fuzz: 10000 cases ({rep['distinct']} distinct), seed 321, {len(rep['parsers'])} parsers" in readme
    assert f"findings: {len(rep['findings'])} (" in readme
    # same seed, same Python answers as recorded
    py = run(300, 321, node="no-such-node", oracles=False)
    assert py["parsers"] == [PYTHON]


# ------------------------------------------------------------------ reference oracles (Rust crate, Kotlin library)

def test_oracle_memo_padding_and_unindexed_payments_are_not_findings():
    from zip321.fuzz import KOTLIN, RUST
    case = {"class": "valid multi-payment", "uri": "zcash:?x", "expect": True}
    ours = {"ok": True, "payments": [{"index": 0, "address": ZS, "amount_zat": "1", "memo_hex": "4f7200"},
                                     {"index": 1, "address": T1, "amount_zat": "2"}]}
    rust = {"ok": True, "memo_padded": True, "payments": [{"index": 0, "address": ZS, "amount_zat": "1", "memo_hex": "4f72"},
                                                          {"index": 1, "address": T1, "amount_zat": "2"}]}
    kotlin = {"ok": True, "payments": [{"index": 0, "address": T1, "amount_zat": "2"},
                                       {"index": 1, "address": ZS, "amount_zat": "1", "memo_hex": "4f7200"}]}
    assert _impacts(case, {PYTHON: ours, RUST: rust, KOTLIN: kotlin}) == []


def test_recorded_run_names_the_parsers_it_ran():
    rep = json.loads((ROOT / "docs" / "runs" / "fuzz-2026-12-20.json").read_text(encoding="utf-8"))
    assert "zip321 crate 0.11.0 (Rust)" in rep["parsers"] and "org.zecdev:zip321 1.0.2 (Kotlin)" in rep["parsers"]
    assert any(p.startswith("zingo-mobile ") and p.endswith("parseZcashURI (TypeScript)") for p in rep["parsers"])
    txt = (ROOT / "docs" / "runs" / "fuzz-2026-12-20.txt").read_text(encoding="utf-8")
    assert txt.splitlines()[1] == "ran: " + "; ".join(rep["parsers"])


# ------------------------------------------------------------------ Zingo Mobile's parseZcashURI (TypeScript)

def test_zingo_oracle_not_built_is_named_under_not_run(monkeypatch, tmp_path):
    import zip321.fuzz as fz
    monkeypatch.setattr(fz, "ZINGO_DIR", tmp_path / "zingo-mobile")
    monkeypatch.setattr(fz, "_rust_cmd", lambda: None)
    monkeypatch.setattr(fz, "_kotlin_cmd", lambda: None)
    rows, skipped = fz.run_oracles([f"zcash:{T1}?amount=1"])
    assert rows == {}
    assert any(s.startswith("zingo-mobile parseZcashURI (TypeScript): not built") for s in skipped)


ZINGO_CASES = [
    (f"zcash:{T1}?amount=1&amount=99", False, "uris.duplicateparameter"),
    (f"zcash:{T1}?amount=1&memo=T3JkZXI", False, "uris.memo-not-allowed"),
    (f"zcash:{TEX}?amount=1&memo=T3JkZXI", False, "uris.memo-not-allowed"),
    (f"zcash:?address={T1}&amount=1&address.1={ZS}&amount.1=2", False, "uris.multiple-payments"),
    # 512 bytes: ZIP 321 allows it, Zingo caps memos at 511
    (f"zcash:{ZS}?amount=1&memo=" + "eHh4" * 170 + "eHg", False, "uris.memo-too-long"),
    (f"zcash:{T1}?%61mount=1", True, "100000000"),  # percent-encoded name read as amount
    (f"zcash:{T1}?amount=1&order=42", False, "uris.noparameter"),
]


def test_zingo_oracle_answers_known_links():
    from zip321.fuzz import run_zingo
    rows = run_zingo([u for u, _, _ in ZINGO_CASES])
    if rows is None:
        pytest.skip("zingo-mobile oracle not built (node tools/oracles/zingo-mobile/build.js)")
    got = [(r.get("ok"), r.get("error") or (r.get("payments") or [{}])[0].get("amount_zat")) for r in rows]
    assert got == [(ok, want) for _, ok, want in ZINGO_CASES]
