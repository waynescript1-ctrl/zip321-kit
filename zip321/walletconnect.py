"""A ZIP 321 link as a WalletConnect ``zcash_transfer`` request (Zcash Wallet Adapter profile).

The Zcash Wallet Adapter (github.com/NoirWallet/zcash-wallet-adapter, 0.2.12) sends payments over
WalletConnect v2 as ``zcash_transfer`` with ``{to, amount, memo?, fundingSource?, type?}`` on the
mainnet chain ``bip122:00040fe8ec8471911baa1db1266ea15d``. Its documented contract: amount a decimal
ZEC string with at most 8 decimals and greater than zero, memo at most 512 UTF-8 bytes and only to a
receiver that takes memos, mainnet ``t1``/``t3``/``zs1``/``u1`` recipients. The dApp side checks only
that ``to`` is not empty; checksums and receivers are left to the wallet.

``transfer_request(uri)`` reads the link with the strict parser of this kit first and refuses what
one ``zcash_transfer`` cannot carry, so a dApp that accepts payment links does not forward
``amount=1%30`` or a hidden second recipient to the wallet. It is not an official WalletConnect
Zcash standard (the adapter's own README says so); it follows that adapter's contract.
"""

from __future__ import annotations

from .errors import Zip321Error
from .uri import parse

CHAIN_ID = "bip122:00040fe8ec8471911baa1db1266ea15d"


class TransferError(ValueError):
    """The link is valid ZIP 321 (or not) but cannot be sent as one zcash_transfer."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def transfer_request(uri: str, funding_source: str = "shielded") -> dict:
    """``{"chainId", "request": {"method": "zcash_transfer", "params": {...}}, "notes": [...]}`` or TransferError."""
    if funding_source not in ("shielded", "transparent"):
        raise TransferError("FUNDING_SOURCE", "fundingSource is 'shielded' or 'transparent'")
    try:
        req = parse(uri, network="main")
    except Zip321Error as exc:
        raise TransferError(exc.code, exc.detail or exc.explanation) from None
    if len(req.payments) != 1:
        raise TransferError("MULTIPLE_PAYMENTS", f"the link has {len(req.payments)} payments; "
                            "zcash_transfer carries one recipient, so the rest would be lost")
    p = req.payments[0]
    if p.asset is not None:
        raise TransferError("ASSET", "req-asset: zcash_transfer sends ZEC only")
    if p.amount_zat is None or p.amount_zat == 0:
        raise TransferError("AMOUNT_REQUIRED", "zcash_transfer needs an amount greater than zero")
    unknown = [k for k in p.other if not k.startswith("req-")]
    params = {"to": p.address, "amount": p.amount_zec}
    notes = []
    if p.memo is not None:
        try:
            params["memo"] = p.memo.decode("utf-8")
        except UnicodeDecodeError:
            raise TransferError("BINARY_MEMO", "the memo is not UTF-8 text; zcash_transfer takes the memo as a string") from None
        if "\x00" in params["memo"]:
            raise TransferError("BINARY_MEMO", "the memo contains NUL bytes; as a string it would not round-trip")
    params["fundingSource"] = funding_source
    params["type"] = funding_source
    if p.label or p.message:
        notes.append("label and message are not part of zcash_transfer; show them to the user before asking the wallet")
    if unknown:
        notes.append("ignored optional parameters: " + ", ".join(sorted(unknown)))
    if p.info is not None and p.info.kind == "tex":
        notes.append("TEX address (ZIP 320): not in the adapter's address matrix (t1, t3, zs1, u1), and the wallet "
                     "must pay it from transparent funds; ask the wallet whether it supports TEX")
    if p.info is not None and p.info.is_transparent_only:
        notes.append("transparent recipient: the amount and the address will be public on chain"
                     + (" (shielded funds are de-shielded)" if funding_source == "shielded" else ""))
    return {"chainId": CHAIN_ID, "request": {"method": "zcash_transfer", "params": params}, "notes": notes}


__all__ = ["CHAIN_ID", "TransferError", "transfer_request"]
