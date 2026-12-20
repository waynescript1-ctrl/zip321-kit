"""The MCP agent run (docs/runs/mcp-agent-x10-2026-12-20.*) replays to the same decisions.

The requests and the policy are frozen in docs/guard/; the test starts the real MCP server over
stdio, as the live run did, and checks every verdict, reason code and decision against the
recorded run. Nothing is paid here; the txids are checked for shape only.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import mcp_agent  # noqa: E402

RUN = json.loads((ROOT / "docs" / "runs" / "mcp-agent-x10-2026-12-20.json").read_text(encoding="utf-8"))
LOG = (ROOT / "docs" / "runs" / "mcp-agent-x10-2026-12-20.txt").read_text(encoding="utf-8")
REQUESTS = json.loads(mcp_agent.REQUESTS.read_text(encoding="utf-8"))["requests"]


@pytest.fixture(scope="module")
def replay():
    return mcp_agent.run(REQUESTS, log=lambda s: None)


def test_the_run_was_live_on_the_frozen_requests():
    assert RUN["live"] is True
    assert [r["uri"] for r in RUN["rows"]] == [r["uri"] for r in REQUESTS]


def test_replay_gives_the_same_decisions(replay):
    got = [(r["id"], r["verdict"], r["codes"], r["decision"]) for r in replay]
    want = [(r["id"], r["verdict"], r["codes"], r["decision"]) for r in RUN["rows"]]
    assert got == want


def test_at_least_six_refusals_for_different_reasons_and_four_payments():
    refused = [r for r in RUN["rows"] if r["decision"] == "REFUSE"]
    paid = [r for r in RUN["rows"] if r["decision"] == "PAY"]
    assert len(refused) >= 6 and len(paid) >= 4
    first_reason = {r["codes"][0] for r in refused}
    assert len(first_reason) >= 6, first_reason
    for code in ("NOT_ALLOWLISTED", "LOOKALIKE", "OVER_PAYMENT_LIMIT", "TOO_MANY_RECIPIENTS",
                 "TEXT_EMBEDDED_ADDRESS", "WRONG_NETWORK", "REPLAY", "MEMO_SEED_PHRASE", "DESHIELDING"):
        assert any(code in r["codes"] for r in refused), code


def test_every_payment_has_a_txid_in_the_log():
    for r in RUN["rows"]:
        if r["decision"] == "PAY":
            assert re.fullmatch(r"[0-9a-f]{64}", r["txid"]), r["id"]
            assert r["confirmations"] >= 1
            assert r["txid"] in LOG and mcp_agent.EXPLORER + r["txid"] in LOG
        else:
            assert "txid" not in r


def test_paid_exactly_the_canonical_link(replay):
    for live, again in zip(RUN["rows"], replay):
        if live["decision"] == "PAY":
            assert live["canonical_uri"] == again["canonical_uri"]
            assert live["amount_zat"] <= 200_000  # every payee's per-payment cap in the policy


def test_agent_refuses_an_allow_it_cannot_pay_as_one_payment():
    two = ("zcash:?address=utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa"
           "&amount=0.0001&address.1=utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa&amount.1=0.0001")
    assert mcp_agent.decide({"verdict": "ALLOW", "canonical_uri": two})["decision"] == "REFUSE"
    assert mcp_agent.decide({"verdict": "ALLOW", "canonical_uri": "zcash:nonsense"})["decision"] == "REFUSE"
    assert mcp_agent.decide({"verdict": "DENY", "reasons": []})["codes"] == ["NO_VERDICT"]


def test_payer_never_uses_the_mainnet_port_or_a_remote_host():
    with pytest.raises(mcp_agent.Refused):
        mcp_agent.Zecd("http://127.0.0.1:18282/", None)
    with pytest.raises(mcp_agent.Refused):
        mcp_agent.Zecd("http://192.0.2.1:18242/", None)
