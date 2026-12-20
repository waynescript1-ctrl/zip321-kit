"""Tricky questions about the kit, each answered by a command that runs: ``python -m zip321 scenarios``.

Every scenario is a question someone asks to break a payment flow ("what if the amount appears twice?",
"what if the refund went to someone else?"), the answer the kit gives, and the exact command line that
shows it. The runner executes those command lines in-process (zip321.cli.main) and checks the exit code
and the reason code in the output; nothing is mocked. Transactions are real testnet transactions
(zip321/vectors/scenarios/*.hex: docs/TXCHECK.md, docs/REFUND.md), so it runs offline.

docs/SCENARIOS.md is generated from this list (``python -m zip321 scenarios --markdown``) and a test
checks that it is up to date.
"""

from __future__ import annotations

import contextlib
import io
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .uri import Payment, build

DATA_PREFIX = "zip321/vectors/scenarios/"
DATA_DIR = Path(__file__).resolve().parent / "vectors" / "scenarios"

CAFE = "utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa"
CAFE_LOOKALIKE = ("utest179hywevhzr9ne934u27uzfxmkulquw0ygg5pcfffph4zmsszpgm085p7svt7jz7ftrn9ynhqgvlf4j8st4qcr4wnts425nwaxs98hmjt")
STRANGER = "utest1wvlgw0jwxl9czx3p9dqt8zr6cwcy404mmupcultz267evaz8v0hesgh8gz04a88adk2xudz6y5tyr4jyupzs52f2nlrzexed0qplm7qk"
CUSTOMER = "utest1slv9uq6vhrcg6ry25m8j4en6zuzx540kanjg4k3sjkd986uwqq9h9smgyvd2qn9nla5w5nzlgsxl736wl6m2fzc7jz7ve5jxeghz0skn"
MAINNET = "u1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqcetkxf"
SEED_WORDS = "abandon ability able about above absent absorb abstract absurd abuse access accident"
POLICY = "docs/guard/agent-policy.json"
TX_MEMO = b"zip321 txcheck live 2026-12-20"


def _uri(address: str, zat: int, memo: bytes | None = None) -> str:
    return build(Payment(address=address, amount_zat=zat, memo=memo), check_addresses=False)


def _refund_uri(order: str) -> str:
    return _uri(CUSTOMER, 30000, f"refund {order} zip321-kit 2026-12-20".encode())


@dataclass(frozen=True)
class Scenario:
    id: str
    question: str
    answer: str
    runs: tuple  # each run: a tuple of CLI arguments after `python -m zip321`
    exit_code: int  # of the last run
    expect: tuple  # substrings of the last run's output
    test: str = "tests/test_scenarios.py"

    def commands(self) -> list[str]:
        return ["python -m zip321 " + " ".join(_quote(a) for a in run) for run in self.runs]


def _quote(arg: str) -> str:
    return '"' + arg + '"' if any(c in arg for c in " &?|;<>()$'") else arg


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("S01", "The address in the link is swapped for one that starts with the same characters as the real payee's.",
             "guard: DENY, LOOKALIKE (same first characters as the allowlisted Cafe, another address)",
             (("guard", "--policy", POLICY, "--dry-run", _uri(CAFE_LOOKALIKE, 30000)),), 1, ("DENY", "LOOKALIKE")),
    Scenario("S02", "One letter of the address is a Cyrillic homoglyph (а U+0430 for a U+0061): it looks identical.",
             "parse: refused, INVALID_CHARACTER (a link is ASCII; the non-ASCII letter is named, never normalized)",
             (("parse", "--network", "test", "zcash:" + CAFE.replace("a", "\u0430", 1) + "?amount=0.001"),), 1,
             ("INVALID_CHARACTER",)),
    Scenario("S03", "The link carries the amount twice (amount=0.001&amount=1): which one is paid?",
             "parse: refused, DUPLICATE_PARAM: neither is paid (ZIP 321 forbids a repeated parameter)",
             (("parse", "--network", "test", f"zcash:{CAFE}?amount=0.001&amount=1"),), 1, ("DUPLICATE_PARAM",)),
    Scenario("S04", "The amount is larger than all ZEC that will ever exist (21,000,001 ZEC).",
             "parse: refused, AMOUNT_TOO_LARGE",
             (("parse", "--network", "test", f"zcash:{CAFE}?amount=21000001"),), 1, ("AMOUNT_TOO_LARGE",)),
    Scenario("S05", "The amount is negative (amount=-1): does the payer receive money?",
             "parse: refused, INVALID_AMOUNT (digits and one '.', nothing else)",
             (("parse", "--network", "test", f"zcash:{CAFE}?amount=-1"),), 1, ("INVALID_AMOUNT",)),
    Scenario("S06", "A mainnet address in a testnet checkout (or the reverse).",
             "parse --network test: refused, NETWORK_MISMATCH",
             (("parse", "--network", "test", f"zcash:{MAINNET}?amount=0.001"),), 1, ("NETWORK_MISMATCH",)),
    Scenario("S07", "A second recipient is hidden in the same link (address.1, amount.1): some wallets show only the first.",
             "guard: DENY, TOO_MANY_RECIPIENTS and NOT_ALLOWLISTED, with the wallets that would hide payment 2",
             (("guard", "--policy", POLICY, "--dry-run",
               f"zcash:?address={CAFE}&amount=0.0003&address.1={STRANGER}&amount.1=0.002"),), 1,
             ("TOO_MANY_RECIPIENTS", "WALLET_HIDDEN_PAYMENT")),
    Scenario("S08", "The memo asks the payer to 'verify the wallet' and carries a seed phrase.",
             "guard: DENY, MEMO_SEED_PHRASE (12 BIP 39 words in a row; the words are not printed back)",
             (("guard", "--policy", POLICY, "--dry-run", _uri(CAFE, 30000, SEED_WORDS.encode())),), 1, ("MEMO_SEED_PHRASE",)),
    Scenario("S09", "The same link is paid a second time (it was forwarded again).",
             "guard with a state file: the first is ALLOW, the second DENY, REPLAY",
             (("guard", "--policy", POLICY, "--state", "{state}", _uri(CAFE, 30000, b"cafe order 1001: latte")),
              ("guard", "--policy", POLICY, "--state", "{state}", _uri(CAFE, 30000, b"cafe order 1001: latte"))), 1,
             ("DENY", "REPLAY")),
    Scenario("S10", "The wallet built the transaction for another recipient than the link (a real testnet transaction, "
                    "d8b99963..., built and never sent).",
             "txcheck: MISMATCH, RECIPIENT_MISSING and EXTRA_OUTPUT, before broadcast",
             (("txcheck", "--tx", "@" + DATA_PREFIX + "txcheck-live-wrong-recipient.hex", "--uri", _uri(CAFE, 100000, TX_MEMO),
               "--ufvk", "@" + DATA_PREFIX + "payer.ufvk.txt", "--spent-zat", "1200000"),), 1,
             ("MISMATCH", "RECIPIENT_MISSING", "EXTRA_OUTPUT")),
    Scenario("S11", "The amount of the link is changed after the transaction was built: the link now asks 0.005, the "
                    "transaction (39e73c6f..., mined on testnet) pays 0.001.",
             "txcheck: MISMATCH, AMOUNT_MISMATCH (request 0.005 ZEC, transaction 0.001 ZEC)",
             (("txcheck", "--tx", "@" + DATA_PREFIX + "txcheck-live-paid.hex", "--uri", _uri(CAFE, 500000, TX_MEMO),
               "--ufvk", "@" + DATA_PREFIX + "payer.ufvk.txt", "--spent-zat", "1200000"),), 1, ("AMOUNT_MISMATCH",)),
    Scenario("S12", "The memo of the link is swapped (another order number), the transaction carries the original one.",
             "txcheck: MISMATCH, MEMO_MISMATCH (the 512-byte memo field is compared exactly)",
             (("txcheck", "--tx", "@" + DATA_PREFIX + "txcheck-live-paid.hex", "--uri", _uri(CAFE, 100000, b"zip321 txcheck live 2026-12-21"),
               "--ufvk", "@" + DATA_PREFIX + "payer.ufvk.txt", "--spent-zat", "1200000"),), 1, ("MEMO_MISMATCH",)),
    Scenario("S13", "The provider says 'refund sent', but the transaction is not confirmed yet.",
             "refund-check: PENDING (exit 3), with the verdict it will have once confirmed and the expiry height",
             (("refund-check", "--request", _refund_uri("R-1"), "--tx", "@" + DATA_PREFIX + "refund-full.hex",
               "--confirmations", "0", "--ufvk", "@" + DATA_PREFIX + "customer.ufvk.txt"),), 3,
             ("PENDING", "once confirmed: REFUNDED")),
    Scenario("S14", "The provider refunded less than it owes (0.00025 of 0.0003 ZEC, a real testnet refund).",
             "refund-check: SHORT, the missing amount, and what to ask the provider",
             (("refund-check", "--request", _refund_uri("R-2"), "--tx", "@" + DATA_PREFIX + "refund-short.hex",
               "--confirmations", "3", "--ufvk", "@" + DATA_PREFIX + "customer.ufvk.txt"),), 1,
             ("SHORT", "0.00005 ZEC", "ask the provider")),
    Scenario("S15", "The provider sent the refund to someone else's shielded address (a real testnet refund).",
             "refund-check: NOT_FOUND with the customer's key alone (nothing reaches it); WRONG_ADDRESS with the "
             "provider's viewing key, which shows where it went",
             (("refund-check", "--request", _refund_uri("R-3"), "--tx", "@" + DATA_PREFIX + "refund-wrong.hex",
               "--confirmations", "3", "--ufvk", "@" + DATA_PREFIX + "customer.ufvk.txt"),
              ("refund-check", "--request", _refund_uri("R-3"), "--tx", "@" + DATA_PREFIX + "refund-wrong.hex",
               "--confirmations", "3", "--ufvk", "@" + DATA_PREFIX + "customer.ufvk.txt",
               "--provider-ufvk", "@" + DATA_PREFIX + "provider.ufvk.txt")), 1,
             ("WRONG_ADDRESS", STRANGER)),
)


def _resolve(arg: str, state: str, root: Path) -> str:
    arg = arg.replace("{state}", state)
    for pre in ("@" + DATA_PREFIX, DATA_PREFIX):
        if arg.startswith(pre):
            return arg.replace(DATA_PREFIX, str(DATA_DIR) + "/", 1)
    if arg == POLICY:
        return str(root / POLICY)
    return arg


def run(s: Scenario) -> tuple[bool, str]:
    """Run the scenario's command lines; (passed, output of the last run)."""
    from .cli import main

    root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory() as tmp:
        state = str(Path(tmp) / "guard-state.json")
        code, out = None, ""
        for argv in s.runs:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    code = main([_resolve(a, state, root) for a in argv])
                except SystemExit as exc:  # argparse
                    code = exc.code
            out = buf.getvalue()
    ok = code == s.exit_code and all(e in out for e in s.expect)
    return ok, out


def markdown() -> str:
    lines = ["# Tricky questions, answered by tests", "",
             "Each row is a question asked to break a payment flow, what zip321-kit does, and the command that shows it.",
             "All of them at once, offline:", "", "```", "python -m zip321 scenarios", "```", "",
             f"It runs the commands below in-process and checks the exit code and the reason code: "
             f"`{len(SCENARIOS)}/{len(SCENARIOS)} PASS`. The same scenarios are the tests of "
             "`tests/test_scenarios.py` (one test each). Transactions are real Zcash testnet transactions "
             "(docs/TXCHECK.md, docs/REFUND.md), stored in `zip321/vectors/scenarios/`. Run from the repository root.", "",
             "| # | Question | What the kit does | Exit |", "|---|---|---|---|"]
    for s in SCENARIOS:
        lines.append(f"| {s.id} | {s.question} | {s.answer} | {s.exit_code} |")
    lines += ["", "## Commands", ""]
    for s in SCENARIOS:
        lines += [f"### {s.id}", "", "```"] + s.commands() + ["```", f"Expected: exit {s.exit_code}, output contains "
                  + ", ".join(f"`{e if len(e) < 40 else e[:20] + '...'}`" for e in s.expect) + ".", ""]
    lines += ["## What these do not show", "",
              "- S01 and S07-S09 depend on the owner's policy (`docs/guard/agent-policy.json`): with no allowlist there "
              "is no lookalike to compare against.",
              "- S13-S15 read the transaction offline with a given confirmation count; `refund-check --txid` looks it up "
              "on lightwalletd instead (docs/REFUND.md).",
              "- A wallet that ignores the kit is not stopped by it: the kit answers before paying (guard), before "
              "broadcasting (txcheck) and after the refund (refund-check); it does not sign or send.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None, out=None) -> int:
    import sys

    out = out or sys.stdout
    args = argv or []
    if "--markdown" in args:
        out.write(markdown())
        return 0
    passed = 0
    for s in SCENARIOS:
        ok, got = run(s)
        passed += ok
        out.write(f"{'PASS' if ok else 'FAIL'}  {s.id}  {s.question}\n")
        out.write(f"        -> {s.answer}\n")
        if not ok or "--verbose" in args:
            out.write("".join(f"        | {line}\n" for line in got.splitlines()[:12]))
    out.write(f"{passed}/{len(SCENARIOS)} PASS\n")
    return 0 if passed == len(SCENARIOS) else 1


__all__ = ["SCENARIOS", "Scenario", "main", "markdown", "run"]
