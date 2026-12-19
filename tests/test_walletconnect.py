"""zip321 walletconnect: a ZIP 321 link as a Zcash Wallet Adapter zcash_transfer request.

The adapter's documented contract (NoirWallet/zcash-wallet-adapter 0.2.12, docs/mobile-wallet-walletconnect.en.md
section 5) is restated below as `adapter_accepts`; every request we produce must satisfy it, and the links the
contract alone would forward but this kit refuses are listed, so the difference is visible.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from zip321.walletconnect import CHAIN_ID, TransferError, transfer_request

ROOT = Path(__file__).resolve().parents[1]
T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"
ZS = "zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn"
UA = "u1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqcetkxf"
TEX = "tex1s2rt77ggv6q989lr49rkgzmh5slsksa9khdgte"


def adapter_accepts(params: dict) -> bool:
    """The dApp-side checks of the adapter's zcash_transfer contract (amount, memo, non-empty `to`)."""
    if not isinstance(params.get("to"), str) or not params["to"].strip():
        return False
    if not re.fullmatch(r"(?:0|[1-9]\d*)(?:\.\d{1,8})?", params.get("amount", "")) or float(params["amount"]) <= 0:
        return False
    if params.get("memo") and len(params["memo"].encode("utf-8")) > 512:
        return False
    return params.get("fundingSource", "shielded") in ("shielded", "transparent")


@pytest.mark.parametrize("uri,to,amount,memo", [
    (f"zcash:{ZS}?amount=0.1&memo=T3JkZXIgNDI", ZS, "0.1", "Order 42"),
    (f"zcash:{UA}?amount=1.23456789", UA, "1.23456789", None),
    (f"zcash:{T1}?amount=21000000", T1, "21000000", None),
    (f"zcash:?address={ZS}&amount=0.00000001", ZS, "0.00000001", None),
])
def test_links_become_one_transfer_the_adapter_accepts(uri, to, amount, memo):
    out = transfer_request(uri)
    assert out["chainId"] == CHAIN_ID and out["request"]["method"] == "zcash_transfer"
    params = out["request"]["params"]
    assert (params["to"], params["amount"], params.get("memo")) == (to, amount, memo)
    assert params["fundingSource"] == params["type"] == "shielded"
    assert adapter_accepts(params)


@pytest.mark.parametrize("uri,code", [
    (f"zcash:{T1}?amount=1%30", "PERCENT_NOT_ALLOWED"),
    (f"zcash:{T1[:-1]}D?amount=1", "INVALID_ADDRESS"),
    (f"zcash:{T1}?amount=21000000.00000001", "AMOUNT_TOO_LARGE"),
    (f"zcash:{T1}?amount=1&memo=SGk", "MEMO_ON_TRANSPARENT"),
    ("zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1", "NETWORK_MISMATCH"),
    (f"zcash:?address={ZS}&amount=0.9&address.1={T1}&amount.1=0.1", "MULTIPLE_PAYMENTS"),
    (f"zcash:{ZS}", "AMOUNT_REQUIRED"),
    (f"zcash:{ZS}?amount=0", "AMOUNT_REQUIRED"),
    (f"zcash:{ZS}?amount=1&memo=_w", "BINARY_MEMO"),
    (f"zcash:{ZS}?amount=1&req-x=1", "UNKNOWN_REQUIRED_PARAM"),
])
def test_links_one_transfer_cannot_carry_are_refused(uri, code):
    with pytest.raises(TransferError) as e:
        transfer_request(uri)
    assert e.value.code == code


def test_what_the_contract_alone_would_forward():
    """These pass the adapter's dApp-side checks if a dApp copies the fields over naively; the kit refuses them."""
    naive = [
        {"to": T1[:-1] + "D", "amount": "1"},              # bad checksum: left to the wallet
        {"to": T1, "amount": "21000001"},                   # over the supply
        {"to": T1, "amount": "1", "memo": "Hi"},            # memo to a transparent address
        {"to": "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU", "amount": "1"},  # testnet address on the mainnet chain
    ]
    assert all(adapter_accepts(p) for p in naive)
    for p in naive:
        memo = "&memo=SGk" if "memo" in p else ""
        with pytest.raises(TransferError):
            transfer_request(f"zcash:{p['to']}?amount={p['amount']}{memo}")


def test_notes_for_label_transparent_and_tex():
    notes = transfer_request(f"zcash:{T1}?amount=1&label=Cafe")["notes"]
    assert any("label and message" in n for n in notes) and any("de-shielded" in n for n in notes)
    assert not any("de-shielded" in n for n in transfer_request(f"zcash:{T1}?amount=1", "transparent")["notes"])
    assert any("TEX address" in n for n in transfer_request(f"zcash:{TEX}?amount=1")["notes"])
    assert transfer_request(f"zcash:{ZS}?amount=1")["notes"] == []


def test_cli():
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    run = lambda *a: subprocess.run([sys.executable, "-m", "zip321", "walletconnect", *a], capture_output=True,
                                    text=True, encoding="utf-8", env=env, cwd=ROOT)
    r = run(f"zcash:{ZS}?amount=0.1&memo=T3JkZXIgNDI")
    assert r.returncode == 0 and json.loads(r.stdout)["request"]["params"]["memo"] == "Order 42"
    r = run(f"zcash:{T1}?amount=1%30")
    assert r.returncode == 1 and "PERCENT_NOT_ALLOWED" in r.stderr
