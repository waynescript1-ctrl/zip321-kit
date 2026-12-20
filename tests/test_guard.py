"""zip321/guard.py, the MCP server and the poisoned-invoice demo: every rule both ways, fail-closed, fuzz."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

from zip321 import Payment, build
from zip321.address import encode_sapling, encode_tex, encode_transparent, encode_unified
from zip321.guard import (
    ALLOW, DENY, REASONS, Guard, Policy, PolicyError, State, check, lookalike, pool_of, receivers, seed_run,
)
from zip321.mcp import TOOL, Server
from zip321.uri import Asset

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from make_lookalike import grind  # noqa: E402

DEMO = json.loads((ROOT / "docs" / "guard" / "poisoned-invoice.json").read_text(encoding="utf-8"))
CAFE_POLICY = ROOT / "docs" / "guard" / "cafe-policy.json"
CAFE = "utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa"
CAFE_LOOKALIKE = "utest179hywevhzr9ne934u27uzfxmkulquw0ygg5pcfffph4zmsszpgm085p7svt7jz7ftrn9ynhqgvlf4j8st4qcr4wnts425nwaxs98hmjt"
HONEST = DEMO["steps"][4]["uri"]


def _h(tag: str, n: int) -> bytes:
    return hashlib.blake2b(tag.encode(), digest_size=n).digest()


ORCH, SAP, PKH = _h("payee orchard", 43), _h("payee sapling", 43), _h("payee p2pkh", 20)
PAYEE_UA = encode_unified("utest", {0x00: PKH, 0x02: SAP, 0x03: ORCH})
PAYEE_ORCHARD_ONLY = encode_unified("utest", {0x03: ORCH})
PAYEE_SAPLING = encode_sapling("test", SAP)
PAYEE_T = encode_transparent("p2pkh", "test", PKH)
PAYEE_TEX = encode_tex("test", PKH)
SHOP = encode_unified("utest", {0x03: _h("shop orchard", 43)})
STRANGER = encode_unified("utest", {0x03: _h("stranger orchard", 43)})
STRANGER_T = encode_transparent("p2pkh", "test", _h("stranger p2pkh", 20))
SMUGGLED = encode_unified("utest", {0x02: _h("foreign sapling", 43), 0x03: ORCH})
SEED12 = "orbit galaxy tunnel window crisp maple velvet harbor cousin pilot sunny ladder"


def policy(**over) -> dict:
    d = {
        "network": "test",
        "payees": [{"name": "Payee", "address": PAYEE_UA}, {"name": "Shop", "address": SHOP}],
        "limits": {"max_per_payment": "0.01", "max_per_day": "0.05", "max_recipients": 1},
    }
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(d.get(k), dict):
            d[k] = {**d[k], **v}
        else:
            d[k] = v
    return d


class Clock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def guard(clock=None, state=None, **over) -> Guard:
    return Guard(Policy.from_dict(policy(**over)), state, clock or Clock())


def uri(address=PAYEE_UA, amount=100_000, memo=None, **kw) -> str:
    return build(Payment(address, amount, None if memo is None else memo.encode("utf-8"), **kw))


def codes(v) -> set[str]:
    return set(v.codes)


# ---------------------------------------------------------------- bundled data


def test_bip39_list_is_the_official_one():
    raw = (ROOT / "zip321" / "_vendor" / "bip39_english.txt").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "2f5eed53a4727b4bf8880d8f3f199efc90e58503646d9ff8eff3a2ed3b24dbda"


def test_every_reason_has_a_message():
    assert all(REASONS.values())


# ---------------------------------------------------------------- policy


@pytest.mark.parametrize("bad, why", [
    ({"network": "mainnet"}, "network"),
    ({"payees": []}, "empty"),
    ({"limits": {"max_per_payment": 0.01}}, "strings"),
    ({"limits": {"max_per_payment": "0,01"}}, "INVALID_AMOUNT"),
    ({"limits": {"max_recipients": 0}}, "max_recipients"),
    ({"allowed_pools": ["orchard", "sprout"]}, "allowed_pools"),
    ({"memo": {"deny_patterns": ["("]}}, "deny_patterns"),
    ({"memo": {"seed_words": 2}}, "seed_words"),
    ({"memo": {"deny_text": ["NOPE"]}}, "deny_text"),
    ({"lookalike": {"prefx": 4}}, "unknown key"),
    ({"allowlist": []}, "unknown key"),
    ({"payees": [{"name": "X", "address": "utest1qqqq"}]}, "INVALID_ADDRESS"),
    ({"payees": [{"name": "X", "address": encode_unified("u", {3: ORCH})}]}, "main address"),
    ({"payees": [{"name": "", "address": PAYEE_UA}]}, "name"),
    ({"payees": [{"name": "A", "address": PAYEE_UA}, {"name": "B", "address": PAYEE_ORCHARD_ONLY}]}, "shares a receiver"),
    ({"replay_window_hours": "1"}, "replay_window_hours"),
])
def test_unusable_policy_is_refused(bad, why):
    with pytest.raises(PolicyError, match=why):
        Policy.from_dict(policy(**bad))
    v = check(uri(), policy(**bad))
    assert v.verdict == DENY and v.codes == ["POLICY_ERROR"]


def test_missing_limits_are_refused():
    d = policy()
    del d["limits"]["max_per_day"]
    with pytest.raises(PolicyError, match="max_per_day"):
        Policy.from_dict(d)


def test_unreadable_policy_file_denies(tmp_path):
    p = tmp_path / "p.json"
    p.write_text("{not json", encoding="utf-8")
    assert check(uri(), p).codes == ["POLICY_ERROR"]
    assert check(uri(), tmp_path / "missing.json").codes == ["POLICY_ERROR"]


# ---------------------------------------------------------------- allowlist by receiver


def test_allowlisted_address_is_allowed():
    v = guard().check(uri())
    assert v.verdict == ALLOW and v.reasons == [] and v.payments[0]["payee"] == "Payee"


def test_uppercase_address_from_a_qr_code_is_the_same_payee():
    v = guard().check(f"zcash:{PAYEE_ORCHARD_ONLY.upper()}?amount=0.001")
    assert v.verdict == ALLOW


def test_payee_receiver_subset_matches_by_receiver_not_by_string():
    assert PAYEE_ORCHARD_ONLY != PAYEE_UA and lookalike(PAYEE_ORCHARD_ONLY, PAYEE_UA)[0] < 4
    v = guard().check(uri(PAYEE_ORCHARD_ONLY))
    assert v.verdict == ALLOW and v.payments[0]["payee"] == "Payee"


def test_payee_sapling_receiver_alone_is_allowed_in_sapling():
    v = guard().check(uri(PAYEE_SAPLING))
    assert v.verdict == ALLOW and v.payments[0]["pool"] == "sapling"


def test_sapling_refused_when_only_orchard_allowed():
    v = guard(allowed_pools=["orchard"]).check(uri(PAYEE_SAPLING))
    assert codes(v) == {"POOL_NOT_ALLOWED"}
    assert guard(allowed_pools=["orchard"]).check(uri(PAYEE_ORCHARD_ONLY)).verdict == ALLOW


def test_unknown_recipient_is_not_allowlisted():
    v = guard().check(uri(STRANGER))
    assert codes(v) == {"NOT_ALLOWLISTED"}


def test_receiver_smuggling():
    v = guard().check(uri(SMUGGLED))
    assert codes(v) == {"RECEIVER_SMUGGLING"}
    assert "orchard" in v.reasons[0].detail and "sapling" in v.reasons[0].detail


def test_receivers_of_every_kind():
    assert receivers(PAYEE_UA) == {("p2pkh", PKH), ("sapling", SAP), ("orchard", ORCH)}
    assert receivers(PAYEE_SAPLING) == {("sapling", SAP)}
    assert receivers(PAYEE_T) == receivers(PAYEE_TEX) == {("p2pkh", PKH)}
    assert [pool_of(a) for a in (PAYEE_UA, PAYEE_SAPLING, PAYEE_T, PAYEE_TEX)] == ["orchard", "sapling", "transparent", "transparent"]
    assert pool_of(encode_unified("utest", {0: PKH, 2: SAP})) == "sapling"


# ---------------------------------------------------------------- pools


def test_payee_transparent_receiver_is_deshielding():
    v = guard().check(uri(PAYEE_T))
    assert codes(v) == {"DESHIELDING"} and v.payments[0]["payee"] == "Payee"


def test_tex_is_deshielding_with_zip320_note():
    v = guard().check(uri(PAYEE_TEX))
    assert codes(v) == {"DESHIELDING"} and "ZIP 320" in v.reasons[0].detail


def test_transparent_needs_both_payee_and_pool_permission():
    payees = [{"name": "Payee", "address": PAYEE_UA, "allow_transparent": True}]
    assert guard(payees=payees, allowed_pools=["orchard", "sapling", "transparent"]).check(uri(PAYEE_T)).verdict == ALLOW
    assert guard(payees=payees, allowed_pools=["orchard", "sapling", "transparent"]).check(uri(PAYEE_TEX)).verdict == ALLOW
    assert codes(guard(payees=payees).check(uri(PAYEE_T))) == {"DESHIELDING"}
    assert codes(guard(allowed_pools=["orchard", "sapling", "transparent"]).check(uri(PAYEE_T))) == {"DESHIELDING"}


def test_stranger_transparent_is_two_reasons():
    assert codes(guard().check(uri(STRANGER_T))) == {"NOT_ALLOWLISTED", "DESHIELDING"}


def test_ua_with_transparent_receiver_is_a_warning_only():
    v = guard().check(uri(PAYEE_UA))
    assert v.verdict == ALLOW and [w.code for w in v.warnings] == ["UA_TRANSPARENT_RECEIVER"]
    assert guard().check(uri(PAYEE_ORCHARD_ONLY)).warnings == []


def test_multi_payment_warns_the_agent_about_the_hidden_payment():
    link = build([Payment(PAYEE_ORCHARD_ONLY, 100_000, index=0), Payment(SHOP, 200_000, index=1)])
    v = guard(limits={"max_recipients": 2}).check(link, record=False)
    assert v.verdict == ALLOW  # a warning, never a reason to deny
    w = {x.code: x for x in v.warnings}
    assert {"WALLET_HIDDEN_PAYMENT", "WALLET_MULTI_PAYMENT"} <= set(w)
    assert "Zodl Android 3.19.0-3.21.2" in w["WALLET_HIDDEN_PAYMENT"].detail
    assert "total 0.003 ZEC" in w["WALLET_HIDDEN_PAYMENT"].detail
    assert "confirm the total" in v.to_json()["warnings"][[x["code"] for x in v.to_json()["warnings"]].index("WALLET_HIDDEN_PAYMENT")]["message"]
    assert "WALLET_HIDDEN_PAYMENT" in v.format()


def test_address_parameter_and_memo_bytes_are_wallet_warnings():
    v = guard().check(f"zcash:?address={PAYEE_ORCHARD_ONLY}&amount=0.001&memo=bGluZSAxCmxpbmUgMg", record=False)
    assert v.verdict == ALLOW
    w = {x.code: x for x in v.warnings}
    assert "Unstoppable" in w["WALLET_ADDRESS_PARAM"].detail and "Edge" in w["WALLET_ADDRESS_PARAM"].detail
    assert w["WALLET_MEMO_BYTES"].payment == 1 and "more than one line" in w["WALLET_MEMO_BYTES"].detail
    assert "WALLET_MEMO_BYTES" not in {x.code for x in guard().check(uri(PAYEE_ORCHARD_ONLY, memo="Order 42")).warnings}


# ---------------------------------------------------------------- lookalikes


def test_demo_lookalike_is_reproducible():
    receiver = hashlib.blake2b(b"zip321-kit lookalike" + DEMO["lookalike_counter"].to_bytes(8, "little"), digest_size=43).digest()
    assert encode_unified("utest", {3: receiver}) == CAFE_LOOKALIKE
    assert lookalike(CAFE_LOOKALIKE, CAFE) == (5, 0)


def test_lookalike_of_the_cafe_is_named():
    v = Guard(Policy.load(CAFE_POLICY), clock=Clock()).check(f"zcash:{CAFE_LOOKALIKE}?amount=0.001")
    assert codes(v) == {"NOT_ALLOWLISTED", "LOOKALIKE"}
    look = next(r for r in v.reasons if r.code == "LOOKALIKE")
    assert "Cafe" in look.detail and "first 5" in look.detail


def test_ground_lookalike_at_the_threshold():
    two = grind(PAYEE_UA, 2)[0]
    lead, trail = lookalike(two, PAYEE_UA)
    assert lead >= 2
    v = guard(lookalike={"prefix": 2}).check(uri(two))
    assert "LOOKALIKE" in codes(v)
    v4 = guard().check(uri(two))
    assert ("LOOKALIKE" in codes(v4)) == (lead >= 4 or trail >= 4 or max(lookalike(two, SHOP)) >= 4)


def test_three_shared_characters_are_not_a_lookalike_at_four():
    three = grind(SHOP, 3, b"three")[0]
    lead, trail = lookalike(three, SHOP)
    assert lead >= 3
    v = guard().check(uri(three))
    assert ("LOOKALIKE" in codes(v)) == (lead >= 4 or trail >= 4)
    assert "NOT_ALLOWLISTED" in codes(v)


def test_transparent_lookalike_of_a_ua_receiver():
    fake = encode_transparent("p2pkh", "test", PKH[:8] + _h("x", 12))
    assert fake != PAYEE_T and lookalike(fake, PAYEE_T)[0] >= 6
    v = guard().check(uri(fake))
    assert {"NOT_ALLOWLISTED", "LOOKALIKE", "DESHIELDING"} == codes(v)
    assert "'Payee'" in next(r for r in v.reasons if r.code == "LOOKALIKE").detail


def test_sapling_lookalike_prefix():
    fake = encode_sapling("test", SAP[:10] + _h("y", 33))
    assert lookalike(fake, PAYEE_SAPLING)[0] >= 10
    assert {"NOT_ALLOWLISTED", "LOOKALIKE"} == codes(guard().check(uri(fake)))


def test_sapling_lookalike_suffix():
    target = PAYEE_SAPLING[-2:]
    i = 0
    while True:
        fake = encode_sapling("test", _h(f"suffix {i}", 43))
        if fake.endswith(target) and lookalike(fake, PAYEE_SAPLING)[0] < 2:
            break
        i += 1
    assert lookalike(fake, PAYEE_SAPLING)[1] >= 2
    v = guard(lookalike={"prefix": 99, "suffix": 2}).check(uri(fake))
    assert "LOOKALIKE" in codes(v) and "last" in next(r for r in v.reasons if r.code == "LOOKALIKE").detail
    assert "LOOKALIKE" not in codes(guard(lookalike={"prefix": 99, "suffix": 3}).check(uri(fake))) or lookalike(fake, PAYEE_SAPLING)[1] >= 3


@pytest.mark.parametrize("a, b, expect", [
    ("utest1abcdefxyz", "utest1abcdqqxyz", (4, 3)),
    ("utest1abcdef", "utest1abcdef", (0, 0)),          # the same address is not a lookalike
    ("utest1abcdef", "ztestsapling1abcdef", (0, 0)),   # another kind of address
    ("UTEST1ABCDEF", "utest1abcxyz", (3, 0)),          # QR codes upper-case Bech32
    ("tmAbcdef", "tmabcdef", (0, 5)),                  # Base58 is case-sensitive
    ("utest1aaaa", "utest1aaaaa", (4, 0)),             # lead and trail never overlap
])
def test_lookalike_edges(a, b, expect):
    assert lookalike(a, b) == expect


def test_lookalike_on_the_other_network_is_wrong_network():
    main_policy = policy(network="main", payees=[{"name": "M", "address": encode_unified("u", {3: ORCH})}])
    v = check(uri(PAYEE_ORCHARD_ONLY), main_policy)
    assert v.codes == ["WRONG_NETWORK"]


# ---------------------------------------------------------------- recipients


def test_hidden_second_recipient():
    v = guard().check(build([Payment(PAYEE_UA, 100_000), Payment(STRANGER, 1)]))
    assert codes(v) == {"TOO_MANY_RECIPIENTS", "NOT_ALLOWLISTED"}
    assert next(r for r in v.reasons if r.code == "NOT_ALLOWLISTED").payment == 2


def test_hidden_recipient_with_zero_amount_still_counts():
    v = guard(limits={"max_recipients": 2}).check(build([Payment(PAYEE_UA, 100_000), Payment(STRANGER, 0)]))
    assert codes(v) == {"NOT_ALLOWLISTED"}


def test_two_allowlisted_payees_within_max_recipients():
    req = build([Payment(PAYEE_UA, 100_000), Payment(SHOP, 200_000)])
    assert codes(guard().check(req)) == {"TOO_MANY_RECIPIENTS"}
    assert guard(limits={"max_recipients": 2}).check(req).verdict == ALLOW


def test_same_payee_twice_under_two_spellings_is_a_split():
    req = build([Payment(PAYEE_UA, 900_000), Payment(PAYEE_ORCHARD_ONLY, 900_000)])
    v = guard(limits={"max_recipients": 2}).check(req)
    assert codes(v) == {"DUPLICATE_PAYEE"}


# ---------------------------------------------------------------- amounts and limits


def test_missing_amount_and_asset():
    assert codes(guard().check(f"zcash:{PAYEE_UA}")) == {"AMOUNT_MISSING"}
    asset = build(Payment(PAYEE_ORCHARD_ONLY, asset=Asset(0, 5, b"\x01" * 66)))
    assert codes(guard().check(asset)) == {"ASSET_NOT_ALLOWED"}


def test_per_payment_limits():
    assert guard().check(uri(amount=1_000_000)).verdict == ALLOW  # exactly 0.01
    assert codes(guard().check(uri(amount=1_000_001))) == {"OVER_PAYMENT_LIMIT"}
    payees = [{"name": "Payee", "address": PAYEE_UA, "max_per_payment": "0.002"}]
    assert codes(guard(payees=payees).check(uri(amount=200_001))) == {"OVER_PAYMENT_LIMIT"}
    assert guard(payees=payees).check(uri(amount=200_000)).verdict == ALLOW


def test_request_total_over_21m_is_denied_not_crashed():
    req = build([Payment(PAYEE_UA, 2 * 10**15), Payment(SHOP, 2 * 10**15)])
    v = guard(limits={"max_recipients": 2}).check(req)
    assert v.verdict == DENY and "GUARD_ERROR" not in v.codes and "OVER_DAILY_LIMIT" in v.codes


def test_per_request_limit():
    req = build([Payment(PAYEE_UA, 600_000), Payment(SHOP, 600_000)])
    g = guard(limits={"max_recipients": 2, "max_per_request": "0.011"})
    assert codes(g.check(req)) == {"OVER_REQUEST_LIMIT"}


def test_daily_limit_rolls_over_24_hours():
    clock = Clock()
    g = guard(clock, limits={"max_per_day": "0.02"})
    assert g.check(uri(amount=1_000_000, memo="a")).verdict == ALLOW
    assert g.check(uri(amount=1_000_000, memo="b")).verdict == ALLOW
    v = g.check(uri(amount=1, memo="c"))
    assert codes(v) == {"OVER_DAILY_LIMIT"}
    clock.t += 24 * 3600
    assert g.check(uri(amount=1_000_000, memo="d")).verdict == ALLOW


def test_velocity():
    clock = Clock()
    g = guard(clock, limits={"max_payments_per_day": 2})
    assert g.check(uri(amount=1, memo="1")).allowed and g.check(uri(amount=1, memo="2")).allowed
    assert codes(g.check(uri(amount=1, memo="3"))) == {"VELOCITY"}


def test_dry_run_does_not_spend():
    g = guard(limits={"max_per_day": "0.01"})
    for _ in range(3):
        assert g.check(uri(amount=1_000_000), record=False).verdict == ALLOW
    assert g.check(uri(amount=1_000_000)).recorded


def test_state_file_persists_and_keeps_no_text(tmp_path):
    state = tmp_path / "state.json"
    clock = Clock()
    assert guard(clock, str(state), limits={"max_per_day": "0.01"}).check(uri(amount=1_000_000, memo="Order 42")).recorded
    text = state.read_text(encoding="utf-8")
    assert "Order 42" not in text and PAYEE_UA not in text and "T3JkZXIgNDI" not in text
    v = guard(clock, str(state), limits={"max_per_day": "0.01"}).check(uri(amount=1, memo="other"))
    assert codes(v) == {"OVER_DAILY_LIMIT"}


def test_corrupt_state_file_denies(tmp_path):
    state = tmp_path / "state.json"
    for bad in ("{", '{"version": 2}', '{"version": 1, "spends": [{"t": "x"}], "seen": []}'):
        state.write_text(bad, encoding="utf-8")
        assert guard(state=str(state)).check(uri()).codes == ["STATE_ERROR"]


def test_policy_state_file_is_relative_to_the_policy(tmp_path):
    p = tmp_path / "policy.json"
    p.write_text(json.dumps(policy(state_file="st/guard.json")), encoding="utf-8")
    assert Guard(Policy.load(p)).check(uri()).recorded
    assert (tmp_path / "st" / "guard.json").exists()


# ---------------------------------------------------------------- memo: seed phrases and keys


@pytest.mark.parametrize("memo", [
    SEED12,
    SEED12.upper(),
    "my words: " + ", ".join(SEED12.split()),
    " ".join(f"{i}.{w}" for i, w in enumerate(SEED12.split(), 1)),
    "\u200b".join(SEED12.split()),                       # zero-width spaces between words
    SEED12.replace("orbit", "\u043erbit").replace("maple", "m\u0430ple"),  # Cyrillic o and a inside Latin words
    "\n".join(SEED12.split()),
    "abandon " * 11 + "about",                            # the BIP 39 test mnemonic
])
def test_seed_phrase_is_denied(memo):
    v = guard().check(uri(PAYEE_ORCHARD_ONLY, memo=memo))
    assert "MEMO_SEED_PHRASE" in codes(v)


@pytest.mark.parametrize("wrap", [
    lambda s: base64.b64encode(s.encode()).decode(),
    lambda s: base64.urlsafe_b64encode(s.encode()).decode().rstrip("="),
    lambda s: s.encode().hex(),
])
def test_wrapped_seed_phrase_is_denied(wrap):
    v = guard().check(uri(PAYEE_ORCHARD_ONLY, memo=wrap(SEED12)))
    assert "MEMO_SEED_PHRASE" in codes(v) and "decoding" in next(r for r in v.reasons if r.code == "MEMO_SEED_PHRASE").detail


def test_eleven_words_pass_and_threshold_is_configurable():
    eleven = " ".join(SEED12.split()[:11])
    assert seed_run(eleven) == 11
    assert guard().check(uri(PAYEE_ORCHARD_ONLY, memo=eleven)).verdict == ALLOW
    assert "MEMO_SEED_PHRASE" in codes(guard(memo={"seed_words": 6}).check(uri(PAYEE_ORCHARD_ONLY, memo=eleven)))


NORMAL_TEXTS = [
    "Thanks for the coffee, see you again next week at the table by the window",
    "order 42 for table seven, latte and a cake, thank you very much",
    "The quick brown fox jumps over the lazy dog while the cat sleeps in the warm sun all day long",
    "Invoice 2026-118: two hours of design work, one logo, three revisions. Due in 14 days.",
    "Rent for December, flat 12, paid on time as agreed with the landlord last month",
    "zip321-kit live test 2026-12-19: this link was built by python -m zip321 make",
    "Оплата за кофе и круассан, столик 7. Спасибо, ждём вас снова на этой неделе!",
    "Счёт № 42 за декабрь: аренда офиса, интернет и уборка. Оплатить до 25 числа.",
    "Пожертвование в фонд школы, на новые книги и компьютеры для детей",
    "Кофе үшін төлем, үстел 7. Рақмет, келесі аптада күтеміз!",
    "Желтоқсан айына пәтер ақысы, 12 пәтер, уақытында төленді",
    "Мектеп қорына қайырымдылық: кітаптар мен компьютерлер үшін",
    "Kofe ushin tolem, ustel 7. Rakhmet! Order for Asel and Nurlan, two lattes",
]


@pytest.mark.parametrize("text", NORMAL_TEXTS)
def test_normal_text_is_not_a_seed_phrase(text):
    assert seed_run(text) < 8
    assert guard().check(uri(PAYEE_ORCHARD_ONLY, memo=text)).verdict == ALLOW


@pytest.mark.parametrize("secret", [
    "uviewtest1" + "q" * 60,
    "here is my key secret-extended-key-test1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq",
    "uivktest1" + "z" * 40,
    "zxviewtestsapling1" + "q" * 80,
    "xprv9s21ZrQH143K3QTDL4LXw2F7HEK3wJUD2nW2nRk4stbPy6cq3jPPqjiChkVvvNKmPGJxWUtg6LnF5kejMRNNU3TGtRBeJgk33yuGBxrMPHi",
    "5HueCGU8rMjxEXxiPuD5BDku4MkFqeZyd4dZ1jvhTVqvbTLvyTJ",
])
def test_key_material_is_denied(secret):
    assert "MEMO_KEY_MATERIAL" in codes(guard().check(uri(PAYEE_ORCHARD_ONLY, memo=secret)))


def test_hex64_is_a_warning():
    v = guard().check(uri(PAYEE_ORCHARD_ONLY, memo="refund of " + "ab" * 32))
    assert v.verdict == ALLOW and [w.code for w in v.warnings] == ["MEMO_HEX_SECRET"]


def test_binary_memo():
    req = build(Payment(PAYEE_ORCHARD_ONLY, 1, b"\xff\x00\x01"))
    assert codes(guard().check(req)) == {"MEMO_BINARY"}
    assert guard(memo={"allow_binary": True}).check(req).verdict == ALLOW


def test_owner_patterns():
    g = guard(memo={"deny_patterns": [r"\bpassword\b", r"\b\d{4} ?\d{4} ?\d{4} ?\d{4}\b"]})
    assert codes(g.check(uri(PAYEE_ORCHARD_ONLY, memo="my PASSWORD is hunter2"))) == {"MEMO_PATTERN"}
    assert codes(g.check(uri(PAYEE_ORCHARD_ONLY, memo="card 4111 1111 1111 1111"))) == {"MEMO_PATTERN"}
    assert g.check(uri(PAYEE_ORCHARD_ONLY, memo="table 7")).verdict == ALLOW


# ---------------------------------------------------------------- text in memo, label, message


def test_address_inside_memo_label_message():
    for kw in ({"memo": f"or pay {STRANGER_T}"}, {"label": f"pay {STRANGER} instead"}, {"message": f"zcash:{STRANGER}"}):
        v = guard().check(uri(PAYEE_ORCHARD_ONLY, **kw))
        assert codes(v) == {"TEXT_EMBEDDED_ADDRESS"}, kw


def test_bidi_invisible_mixed_script():
    assert codes(guard().check(uri(PAYEE_ORCHARD_ONLY, message="pay \u202ekcab\u202c"))) == {"TEXT_BIDI_CONTROL"}
    assert codes(guard().check(uri(PAYEE_ORCHARD_ONLY, label="Ca\u200bfe"))) == {"TEXT_INVISIBLE_CHAR"}
    assert codes(guard().check(uri(PAYEE_ORCHARD_ONLY, label="Z\u0441ash Cafe"))) == {"TEXT_MIXED_SCRIPT"}
    assert guard(memo={"deny_text": []}).check(uri(PAYEE_ORCHARD_ONLY, label="Z\u0441ash Cafe")).verdict == ALLOW


def test_long_label_and_unknown_param_are_warnings():
    v = guard().check(uri(PAYEE_ORCHARD_ONLY, label="x" * 70) + "&foo=1")
    assert v.verdict == ALLOW and {w.code for w in v.warnings} == {"LABEL_TOO_LONG", "IGNORED_PARAM"}


# ---------------------------------------------------------------- replay


def test_replay_same_request():
    clock = Clock()
    g = guard(clock)
    assert g.check(uri(memo="invoice 7")).verdict == ALLOW
    assert codes(g.check(uri(memo="invoice 7"))) == {"REPLAY"}
    clock.t += 24 * 3600
    assert g.check(uri(memo="invoice 7")).verdict == ALLOW


def test_replay_same_memo_other_amount_or_spelling():
    g = guard()
    assert g.check(uri(PAYEE_UA, amount=1000, memo="invoice 8")).verdict == ALLOW
    assert codes(g.check(uri(PAYEE_ORCHARD_ONLY, amount=2000, memo="invoice 8"))) == {"REPLAY"}
    assert g.check(uri(PAYEE_ORCHARD_ONLY, amount=1000, memo="invoice 9")).verdict == ALLOW
    assert g.check(uri(SHOP, amount=1000, memo="invoice 8")).verdict == ALLOW  # another payee's invoice 8


def test_denied_request_is_not_remembered_and_window_can_be_zero():
    g = guard()
    assert not g.check(uri(amount=10**9, memo="x")).allowed
    assert g.check(uri(amount=1000, memo="x")).allowed
    g0 = guard(replay_window_hours=0)
    assert g0.check(uri(memo="y")).allowed and g0.check(uri(memo="y")).allowed


# ---------------------------------------------------------------- network, syntax, fail closed


def test_wrong_network_and_invalid_uri():
    assert check(f"zcash:{encode_unified('u', {3: ORCH})}?amount=1", policy()).codes == ["WRONG_NETWORK"]
    assert guard().check("zcash:" + PAYEE_UA + "?amount=1%30").codes == ["INVALID_URI"]
    assert guard().check("bitcoin:abc").codes == ["INVALID_URI"]
    assert guard().check(None).codes == ["INVALID_URI"]
    assert guard().check(f"zcash:{PAYEE_UA}?amount=1&req-x=1").codes == ["INVALID_URI"]


def test_internal_error_fails_closed(monkeypatch):
    import zip321.guard as G

    g = guard()
    monkeypatch.setattr(G, "receivers", lambda a: (_ for _ in ()).throw(RuntimeError("boom")))
    v = g.check(uri())
    assert v.verdict == DENY and v.codes == ["GUARD_ERROR"] and "boom" in v.reasons[0].detail


def test_canonical_uri_is_what_gets_paid():
    messy = f"zcash:?AMOUNT=0.0010&address={PAYEE_ORCHARD_ONLY.upper()}&memo=aGk"
    v = guard().check(messy)
    assert v.allowed and v.canonical_uri == build(Payment(PAYEE_ORCHARD_ONLY.upper(), 100_000, b"hi"))


def test_fuzz_never_crashes_on_10k_generated_uris():
    rng = random.Random(321)
    g = Guard(Policy.from_dict(policy(limits={"max_recipients": 3, "max_per_day": "21000000"}, replay_window_hours=0)), clock=Clock())
    addrs = [PAYEE_UA, PAYEE_ORCHARD_ONLY, PAYEE_SAPLING, PAYEE_T, PAYEE_TEX, SHOP, STRANGER, STRANGER_T, SMUGGLED,
             CAFE, CAFE_LOOKALIKE, encode_unified("u", {3: ORCH})]
    words = SEED12.split() + ["table", "кофе", "\u200b", "\u202e", STRANGER_T, "zcash:", "%", "&", "="]
    alphabet = "abcxyz019%&=.?:-_~+/ \u0441\u200b\u202eé"
    seen = {ALLOW: 0, DENY: 0}
    for _ in range(10_000):
        n = rng.choice((1, 1, 1, 2, 3))
        pays = []
        for _ in range(n):
            memo = " ".join(rng.choice(words) for _ in range(rng.randrange(0, 14))).encode() if rng.random() < 0.5 else None
            addr = rng.choice(addrs)
            if memo is not None and pool_of(addr) == "transparent" and addr != SMUGGLED:
                memo = None
            pays.append(Payment(addr, rng.choice((None, 0, 1, 100_000, 10**6, 10**15)), memo,
                                label=rng.choice((None, "Cafe", "Z\u0441ash"))))
        try:
            u = build(pays)
        except Exception:
            u = "zcash:" + addrs[0]
        if rng.random() < 0.5:  # mutate the text
            for _ in range(rng.randrange(1, 4)):
                i = rng.randrange(len(u) + 1)
                op = rng.random()
                if op < 0.4:
                    u = u[:i] + rng.choice(alphabet) + u[i:]
                elif op < 0.7:
                    u = u[:i] + u[i + 1:]
                else:
                    u = u[:i] + rng.choice(alphabet) + u[i + 1:]
        v = g.check(u)
        assert v.verdict in (ALLOW, DENY)
        assert "GUARD_ERROR" not in v.codes, (u, v.reasons)
        assert (v.verdict == DENY) == bool(v.reasons)
        seen[v.verdict] += 1
    assert seen[ALLOW] > 100 and seen[DENY] > 1000


# ---------------------------------------------------------------- CLI


def _cli(*args, cwd=ROOT):
    return subprocess.run([sys.executable, "-m", "zip321", *args], capture_output=True, text=True, encoding="utf-8", cwd=cwd)


def test_cli_guard_exit_codes(tmp_path):
    pol = tmp_path / "p.json"
    pol.write_text(json.dumps(policy()), encoding="utf-8")
    ok = _cli("guard", uri(), "--policy", str(pol))
    assert ok.returncode == 0 and ok.stdout.startswith("ALLOW") and "pay exactly: zcash:" in ok.stdout
    bad = _cli("guard", uri(STRANGER), "--policy", str(pol), "--json")
    assert bad.returncode == 1 and json.loads(bad.stdout)["reasons"][0]["code"] == "NOT_ALLOWLISTED"
    pol.write_text("{}", encoding="utf-8")
    broken = _cli("guard", uri(), "--policy", str(pol))
    assert broken.returncode == 2 and "POLICY_ERROR" in broken.stdout


def test_cli_guard_state_and_dry_run(tmp_path):
    pol = tmp_path / "p.json"
    pol.write_text(json.dumps(policy()), encoding="utf-8")
    st = tmp_path / "s.json"
    u = uri(memo="once")
    assert _cli("guard", u, "--policy", str(pol), "--state", str(st), "--dry-run").returncode == 0
    assert not st.exists()
    assert _cli("guard", u, "--policy", str(pol), "--state", str(st)).returncode == 0
    again = _cli("guard", u, "--policy", str(pol), "--state", str(st), "--json")
    assert again.returncode == 1 and json.loads(again.stdout)["reasons"][0]["code"] == "REPLAY"


# ---------------------------------------------------------------- MCP server


def test_mcp_handle_in_process():
    s = Server(Guard(Policy.from_dict(policy()), clock=Clock()))
    init = s.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
    assert init["result"]["protocolVersion"] == "2024-11-05" and "tools" in init["result"]["capabilities"]
    newer = s.handle({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "2099-01-01"}})
    assert newer["result"]["protocolVersion"] == "2025-06-18"
    assert s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert s.handle({"jsonrpc": "2.0", "id": 3, "method": "ping"})["result"] == {}
    assert s.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})["result"]["tools"] == [TOOL]
    call = s.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                     "params": {"name": "check_payment_request", "arguments": {"uri": uri(STRANGER)}}})
    assert call["result"]["structuredContent"]["verdict"] == DENY and not call["result"]["isError"]
    assert json.loads(call["result"]["content"][0]["text"]) == call["result"]["structuredContent"]
    bad_args = s.handle({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                         "params": {"name": "check_payment_request", "arguments": {"uri": 5}}})
    assert bad_args["result"]["isError"] and "DENY" in bad_args["result"]["content"][0]["text"]
    assert s.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "pay"}})["error"]["code"] == -32602
    assert s.handle({"jsonrpc": "2.0", "id": 8, "method": "resources/list"})["error"]["code"] == -32601
    assert s.handle({"id": 9, "method": "ping"})["error"]["code"] == -32600
    assert s.handle([1])["error"]["code"] == -32600


def test_mcp_tool_schema_has_no_policy_or_origin_field():
    props = TOOL["inputSchema"]["properties"]
    assert set(props) == {"uri", "record"} and TOOL["inputSchema"]["additionalProperties"] is False


def test_mcp_round_trip_over_stdio(tmp_path):
    pol = tmp_path / "p.json"
    pol.write_text(json.dumps(policy()), encoding="utf-8")
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                                     "clientInfo": {"name": "t", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "check_payment_request", "arguments": {"uri": uri(memo="Кофе")}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "check_payment_request", "arguments": {"uri": uri(memo="Кофе")}}},
    ]
    body = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in msgs) + "not json\n"
    proc = subprocess.run([sys.executable, "-m", "zip321", "mcp", "--policy", str(pol)], input=body.encode("utf-8"),
                          capture_output=True, cwd=ROOT, timeout=60)
    assert proc.returncode == 0, proc.stderr
    replies = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines()]
    assert [r.get("id") for r in replies] == [1, 2, 3, 4, None]
    assert replies[0]["result"]["serverInfo"]["name"] == "zip321-guard"
    assert replies[1]["result"]["tools"][0]["name"] == "check_payment_request"
    assert replies[2]["result"]["structuredContent"]["verdict"] == ALLOW
    assert [r["code"] for r in replies[3]["result"]["structuredContent"]["reasons"]] == ["REPLAY"]
    assert replies[4]["error"]["code"] == -32700
    assert b"zip321-guard: policy" in proc.stderr


def test_mcp_refuses_to_start_with_a_bad_policy(tmp_path):
    pol = tmp_path / "p.json"
    pol.write_text("{}", encoding="utf-8")
    proc = _cli("mcp", "--policy", str(pol))
    assert proc.returncode == 2 and "policy error" in proc.stderr


# ---------------------------------------------------------------- the poisoned-invoice demo


def test_demo_honest_invoice_is_the_link_paid_on_testnet():
    live = (ROOT / "docs" / "LIVE_PAYMENT.md").read_text(encoding="utf-8")
    assert HONEST in live and "9f76e7ed02d46e7eb6901926d2b4aaf52960d4c2c45a2acec072cfa5bce23817" in live
    assert json.loads(CAFE_POLICY.read_text(encoding="utf-8"))["payees"][0]["address"] == CAFE


def test_demo_verdicts_in_process():
    g = Guard(Policy.load(CAFE_POLICY), clock=Clock())
    for step in DEMO["steps"]:
        v = g.check(step["uri"])
        assert v.verdict == step["expect"], step["name"]
        assert set(step["codes"]) <= codes(v), (step["name"], v.codes)


def test_demo_script_over_mcp():
    proc = subprocess.run([sys.executable, str(ROOT / "tools" / "guard_demo.py")], capture_output=True, text=True,
                          encoding="utf-8", cwd=ROOT, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.count("[ok]") == len(DEMO["steps"]) == 6
    assert "no model is called" in proc.stdout


def test_state_class_round_trip(tmp_path):
    p = tmp_path / "s.json"
    s = State(str(p))
    s.spends.append({"t": 1.0, "zat": 5, "payee": "A"})
    s.seen.append({"t": 1.0, "h": "ab"})
    s.save()
    assert State(str(p)).spends == s.spends and copy.deepcopy(State(str(p)).seen) == s.seen
