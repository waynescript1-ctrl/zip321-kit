"""Shielded-only guard: flag recipients that can be paid transparently.

ZIP 321 accepts transparent recipients, so a parser must too. A merchant or a
wallet that only wants shielded payments can run this check on top of parse():

* a transparent address (t1/t3 on mainnet, tm/t2 on testnet) or a TEX address
  (ZIP 320) is always paid transparently;
* a Unified Address (ZIP 316) with a P2PKH or P2SH receiver lets a wallet
  that does not support the shielded receivers pay the transparent one, and the
  transparent receiver is visible to anyone who decodes the address.

A Unified Address whose receivers are all shielded (Sapling, Orchard) passes.
"""

from __future__ import annotations

from dataclasses import dataclass

from .address import AddressInfo, decode_address
from .uri import PaymentRequest

TRANSPARENT_RECEIVERS = ("p2pkh", "p2sh")


def transparent_parts(info: AddressInfo) -> list[str]:
    """Names of the transparent parts of an address; empty for a fully shielded one."""
    if info.kind in TRANSPARENT_RECEIVERS or info.kind == "tex":
        return [info.kind]
    if info.kind == "unified":
        return [r for r in info.receivers if r in TRANSPARENT_RECEIVERS]
    return []


@dataclass(frozen=True)
class ShieldedIssue:
    payment: int  # position in the request, from 1
    paramindex: int  # the ZIP 321 paramindex (0 = no suffix)
    address: str
    kind: str  # p2pkh | p2sh | tex | unified
    transparent: tuple[str, ...]
    code: str  # TRANSPARENT_ADDRESS | UA_TRANSPARENT_RECEIVER

    @property
    def message(self) -> str:
        if self.code == "TRANSPARENT_ADDRESS":
            return f"payment {self.payment}: {self.kind} address is transparent; amount and both addresses are public on-chain"
        return (
            f"payment {self.payment}: Unified Address has a transparent receiver ({', '.join(self.transparent)}); "
            "a wallet without shielded support can pay it transparently (ZIP 316)"
        )

    def to_json(self) -> dict:
        return {
            "payment": self.payment,
            "paramindex": self.paramindex,
            "address": self.address,
            "kind": self.kind,
            "transparent": list(self.transparent),
            "code": self.code,
            "message": self.message,
        }


def check_address(address: str | AddressInfo) -> list[str]:
    info = address if isinstance(address, AddressInfo) else decode_address(address)
    return transparent_parts(info)


def shielded_only_issues(req: PaymentRequest) -> list[ShieldedIssue]:
    """Every recipient of a parsed request that is not fully shielded."""
    issues = []
    for n, p in enumerate(req.payments, 1):
        info = p.info or decode_address(p.address)
        parts = transparent_parts(info)
        if parts:
            code = "UA_TRANSPARENT_RECEIVER" if info.kind == "unified" else "TRANSPARENT_ADDRESS"
            issues.append(ShieldedIssue(n, p.index, p.address, info.kind, tuple(parts), code))
    return issues
