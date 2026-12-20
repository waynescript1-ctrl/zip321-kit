"""Did the refund arrive? A refund transaction checked against the refund request, with the receiver's viewing key.

A swap, an exchange or a shop owes a customer a refund. The customer (or their support desk) has:
the refund request (a ZIP 321 link: refund address, amount, memo), the txid the provider gave, and the
customer's own Unified Full Viewing Key. ``check_refund`` answers one of:

* ``REFUNDED``: the requested amount (or more) reached the requested address, confirmed;
* ``SHORT``: it reached the customer, but less than requested;
* ``WRONG_ADDRESS``: the transaction pays someone else (a transparent output, or a shielded output the
  provider's outgoing viewing key opens) and nothing reaches the customer;
* ``NOT_FOUND``: no such transaction on chain, it expired unmined, or it pays nothing this key can read;
* ``PENDING``: the transaction is in the mempool or has fewer confirmations than required; the report
  says which verdict it will have once confirmed (``expected``).

How the outputs are read (all in pure Python, zip321/txcheck.py and zip321/sapling.py): Orchard and
Ironwood outputs are trial-decrypted with the customer's external and internal incoming viewing keys,
Sapling outputs with the external Sapling incoming viewing key, and each note is recomputed against its
on-chain commitment (cmx, cmu), so a ciphertext cannot claim a value the chain does not hold. Transparent outputs are public. With the provider's UFVK (optional) its outgoing
viewing key opens what the provider paid to anyone, which is how a shielded wrong address is shown.

The transaction comes from a lightwalletd server (GetTransaction, read-only, no keys sent), or is given
as raw hex with its confirmation count (offline). The viewing key never leaves this process.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import sapling as _sap
from .errors import Zip321Error
from .txcheck import (MEMO_SIZE, TxFormatError, _display, _memo_text, _receivers, _zec, diversify_hash, open_with_ivk,
                      open_with_ovk, parse_tx, parse_ufvk, point_encode, point_mul, script_receiver)
from .uri import parse

SCHEMA = "zip321-kit/refund-check/v1"
REFUNDED, SHORT, WRONG_ADDRESS, NOT_FOUND, PENDING = "REFUNDED", "SHORT", "WRONG_ADDRESS", "NOT_FOUND", "PENDING"
EXIT = {REFUNDED: 0, SHORT: 1, WRONG_ADDRESS: 1, NOT_FOUND: 1, PENDING: 3}
BLOCK_SECONDS = 75

WARNINGS = {
    "OVERPAID": "more than the requested amount arrived",
    "OTHER_ADDRESS_SAME_WALLET": "part of the refund reached another address of the same wallet, not the requested one",
    "MEMO_MISMATCH": "the refund carries another memo than the request",
    "MEMO_MISSING": "the request has a memo, the refund carries none",
    "AMOUNT_NOT_IN_REQUEST": "the request names no amount: completeness cannot be judged",
    "NOTE_MISMATCH": "an output decrypts to a note its on-chain commitment does not hold: it is ignored",
    "PAID_ELSEWHERE_TOO": "the transaction also pays someone else",
    "UNREADABLE_OUTPUTS": "some outputs no given key opens (padding, change, or payments to others)",
    "SAPLING_NO_KEY": "the transaction has Sapling outputs and the customer's viewing key has no Sapling part: "
                      "a Sapling refund cannot be read with this key",
}


class RefundInputError(ValueError):
    """The request or the key cannot be used: no verdict (exit 2)."""


@dataclass
class RefundReport:
    verdict: str
    expected: str | None = None  # with PENDING: the verdict once confirmed
    reason: str = ""
    request: dict = field(default_factory=dict)
    txid: str | None = None
    height: int | None = None
    tip: int | None = None
    confirmations: int | None = None
    min_confirmations: int = 3
    expiry_height: int | None = None
    requested_zat: int | None = None
    received_zat: int = 0
    to_requested_address_zat: int = 0
    difference_zat: int | None = None
    fee_zat: int | None = None
    outputs: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    ask_provider: list = field(default_factory=list)
    next_step: str = ""
    source: str = ""
    found: bool = False

    @property
    def exit_code(self) -> int:
        return EXIT[self.verdict]

    def to_json(self) -> dict:
        return {"schema": SCHEMA, "verdict": self.verdict, "expected": self.expected, "reason": self.reason,
                "request": self.request, "txid": self.txid, "height": self.height, "tip": self.tip,
                "found": self.found, "confirmations": self.confirmations, "min_confirmations": self.min_confirmations,
                "expiry_height": self.expiry_height, "requested_zat": self.requested_zat,
                "received_zat": self.received_zat, "to_requested_address_zat": self.to_requested_address_zat,
                "difference_zat": self.difference_zat, "fee_zat": self.fee_zat, "outputs": self.outputs,
                "warnings": [{"code": c, "message": WARNINGS[c], "detail": d} for c, d in self.warnings],
                "support": {"next_step": self.next_step, "ask_provider": self.ask_provider}, "source": self.source}

    def format(self) -> str:
        """The report for a support desk: what happened, then what to ask the provider."""
        head = self.verdict + (f" (once confirmed: {self.expected})" if self.expected else "")
        lines = [f"REFUND CHECK: {head}", f"  {self.reason}"]
        r = self.request
        if r:
            memo = f", memo {r['memo']!r}" if r.get("memo") is not None else ""
            amt = "no amount" if r.get("amount_zat") is None else f"{_zec(r['amount_zat'])} ZEC"
            lines.append(f"  request:      {amt} to {_short(r['address'])}{memo}")
        if self.txid:
            where = ("not found" if not self.found else "mempool" if self.confirmations == 0 else
                     f"block {self.height}" if self.height else "given offline")
            conf = "" if self.confirmations is None else f", {self.confirmations} confirmation(s), {self.min_confirmations} required"
            lines.append(f"  transaction:  {self.txid} ({where}{conf})")
        if self.found:
            lines.append(f"  received:     {_zec(self.received_zat)} ZEC by this key, "
                         f"{_zec(self.to_requested_address_zat)} ZEC to the requested address")
            if self.difference_zat:
                word = "short by" if self.difference_zat < 0 else "over by"
                lines.append(f"  difference:   {word} {_zec(abs(self.difference_zat))} ZEC")
        for o in self.outputs:
            memo = f", memo {o['memo_text']!r}" if o.get("memo_text") else ""
            val = "?" if o["value_zat"] is None else _zec(o["value_zat"]) + " ZEC"
            to = _short(o["address"]) if o.get("address") else "unknown"
            lines.append(f"    output {o['n']} ({o['pool']}): {val} to {to}{memo} -> {o['role']}")
        for c, d in self.warnings:
            lines.append(f"  warn: {c}  {WARNINGS[c]}" + (f" ({d})" if d else ""))
        lines.append(f"  next step: {self.next_step}")
        if self.ask_provider:
            lines.append("  ask the provider:")
            lines += [f"    {i}. {q}" for i, q in enumerate(self.ask_provider, 1)]
        return "\n".join(lines)


def _short(addr: str) -> str:
    return addr if len(addr) <= 30 else f"{addr[:16]}...{addr[-8:]}"


def _owns(keys, receiver: bytes) -> bool:
    """An Orchard receiver d || pk_d belongs to the key when pk_d = [ivk] g_d (external or internal scope)."""
    if keys.orchard_ivk is None:
        return False
    g_d = diversify_hash(receiver[:11])
    return any(point_encode(point_mul(ivk, g_d)) == receiver[11:] for ivk in (keys.orchard_ivk, keys.orchard_ivk_internal))


def _open(a, keys, provider) -> dict:
    """One Orchard/Ironwood action: the customer's IVKs first (a payment to them), then the provider's OVKs."""
    for scope, ivk in (("external", keys.orchard_ivk), ("internal", keys.orchard_ivk_internal)):
        got = open_with_ivk(ivk, a.nullifier, a.cmx, a.epk, a.enc)
        if got is not None:
            return {"rcv": ("orchard", got.recipient), "value": got.value, "memo": got.memo, "ok": got.epk_ok and got.cmx_ok,
                    "by": f"customer {scope} IVK", "customer": True}
    if provider is not None and provider.orchard_ivk is not None:
        for scope, ivk in (("internal", provider.orchard_ivk_internal), ("external", provider.orchard_ivk)):
            got = open_with_ivk(ivk, a.nullifier, a.cmx, a.epk, a.enc)
            if got is not None:
                return {"rcv": ("orchard", got.recipient), "value": got.value, "memo": got.memo,
                        "ok": got.epk_ok and got.cmx_ok, "by": f"provider {scope} IVK", "provider_own": True}
        for scope, ovk in (("external", provider.orchard_ovk), ("internal", provider.orchard_ovk_internal)):
            got = open_with_ovk(ovk, a.cv, a.nullifier, a.cmx, a.epk, a.enc, a.out)
            if got is not None:
                return {"rcv": ("orchard", got.recipient), "value": got.value, "memo": got.memo,
                        "ok": got.epk_ok and got.cmx_ok, "by": f"provider {scope} OVK"}
    return {"rcv": None, "value": None, "memo": None, "ok": None, "by": None}


def _open_sapling(o, keys, provider) -> dict:
    """One Sapling output: the customer's Sapling IVK first, then the provider's (its own address), then its OVK."""
    if keys.sapling_ivk is not None:
        got = _sap.open_with_ivk(keys.sapling_ivk, o.cmu, o.epk, o.enc)
        if got is not None:
            return {"rcv": ("sapling", got.recipient), "value": got.value, "memo": got.memo, "ok": got.epk_ok and got.cmx_ok,
                    "by": "customer Sapling IVK", "customer": True}
    if provider is not None and provider.sapling_ivk is not None:
        got = _sap.open_with_ivk(provider.sapling_ivk, o.cmu, o.epk, o.enc)
        if got is not None:
            return {"rcv": ("sapling", got.recipient), "value": got.value, "memo": got.memo,
                    "ok": got.epk_ok and got.cmx_ok, "by": "provider Sapling IVK", "provider_own": True}
        got = _sap.open_with_ovk(provider.sapling_ovk, o.cv, o.cmu, o.epk, o.enc, o.out)
        if got is not None:
            return {"rcv": ("sapling", got.recipient), "value": got.value, "memo": got.memo,
                    "ok": got.epk_ok and got.cmx_ok, "by": "provider Sapling OVK"}
    return {"rcv": None, "value": None, "memo": None, "ok": None, "by": None}


def check_refund(uri: str, ufvk: str, *, tx_hex: str | None, txid: str | None = None, height: int | None = None,
                 tip: int | None = None, confirmations: int | None = None, min_confirmations: int = 3,
                 provider_ufvk: str | None = None, source: str = "") -> RefundReport:
    """The verdict for one refund. ``tx_hex`` None means the transaction was not found.

    Confirmations: given directly, or computed from ``height`` and ``tip`` (height 0 = mempool).
    Raises RefundInputError when the request or a key is unusable."""
    try:
        keys = parse_ufvk(ufvk)
    except (ValueError, Zip321Error) as exc:
        raise RefundInputError(f"the customer's viewing key: {exc}") from None
    if keys.orchard_ivk is None and keys.sapling_ivk is None:
        raise RefundInputError("the customer's viewing key has no Orchard or Sapling part")
    provider = None
    if provider_ufvk:
        try:
            provider = parse_ufvk(provider_ufvk)
        except (ValueError, Zip321Error) as exc:
            raise RefundInputError(f"the provider's viewing key: {exc}") from None
        if provider.network != keys.network or (provider.orchard_ovk is None and provider.sapling_ovk is None):
            raise RefundInputError("the provider's viewing key is for another network or has no shielded part")
    net = keys.network
    try:
        req = parse(uri.strip(), network=net)
    except Zip321Error as exc:
        raise RefundInputError(f"the refund request: {exc.code}" + (f" ({exc.detail})" if exc.detail else "")
                               + (f"; the viewing key is a {net} key" if exc.code in ("NETWORK_MISMATCH", "MIXED_NETWORKS") else "")) from None
    if len(req.payments) != 1:
        raise RefundInputError(f"a refund request names one recipient, this one names {len(req.payments)}")
    p = req.payments[0]
    rcvs = _receivers(p.address)
    orchard = [raw for kind, raw in rcvs if kind == "orchard"]
    sapling = [raw for kind, raw in rcvs if kind == "sapling"]
    if orchard and not any(_owns(keys, raw) for raw in orchard):
        raise RefundInputError("this viewing key does not own the refund address of the request (its Orchard receiver "
                               "is not derived from the key): give the viewing key of the wallet that should receive the refund")
    if sapling and keys.sapling_ivk is None:
        if not orchard:
            raise RefundInputError("the refund address is a Sapling address and this viewing key has no Sapling part: "
                                   "a Sapling refund cannot be read with it; give the full UFVK of the receiving wallet")
    elif sapling and not any(_sap.owns(keys.sapling_ivk, raw) for raw in sapling):
        raise RefundInputError("this viewing key does not own the refund address of the request (its Sapling receiver "
                               "is not derived from the key): give the viewing key of the wallet that should receive the refund")
    rep = RefundReport(NOT_FOUND, txid=txid, min_confirmations=min_confirmations, requested_zat=p.amount_zat, source=source,
                       request={"address": p.address, "amount_zat": p.amount_zat,
                                "memo": (_memo_text(p.memo) if _memo_text(p.memo) is not None else p.memo.hex()) if p.memo else None,
                                "network": net})
    addr = p.address

    if tx_hex is None:
        rep.reason = "no transaction with this txid on chain or in the mempool"
        rep.next_step = "do not close the case: the refund has not been sent, or the txid is wrong"
        rep.ask_provider = [f"the exact txid of the refund (64 hex characters); {txid or 'the one given'} is not on chain",
                            "whether the refund was broadcast at all, and when",
                            "the raw transaction (hex) if they have it: it can be checked offline with --tx"]
        return rep
    try:
        tx = parse_tx(bytes.fromhex("".join(tx_hex.split())))
    except (ValueError, TxFormatError) as exc:
        raise RefundInputError(f"the transaction cannot be read: {exc}") from None
    rep.expiry_height = tx.expiry_height or None
    rep.height, rep.tip = height, tip
    if confirmations is None and height is not None and tip is not None:
        confirmations = 0 if height == 0 else max(0, tip - height + 1)
    if confirmations is None:
        confirmations = 0
    rep.confirmations, rep.found = confirmations, True

    want = _receivers(addr)
    outs = []
    for n, (value, script, _s) in enumerate(tx.tout):
        rcv = script_receiver(script)
        outs.append({"pool": "transparent", "rcv": rcv, "value": value, "memo": None, "ok": True, "by": "public"})
    for so in tx.sapling_outs:
        outs.append({"pool": "sapling", **_open_sapling(so, keys, provider)})
    for a in tx.actions:
        outs.append({"pool": a.pool, **(_open(a, keys, provider) if keys.orchard_ivk is not None else
                                        {"rcv": None, "value": None, "memo": None, "ok": None, "by": None})})

    to_req = to_wallet = 0
    elsewhere, memos = [], []
    for i, o in enumerate(outs):
        if o["ok"] is False:
            role = "rejected: the ciphertext does not match the note commitment"
            rep.warnings.append(("NOTE_MISMATCH", f"output {i}"))
        elif o["rcv"] is not None and o["rcv"] in want:
            role, to_req = "refund to the requested address", to_req + o["value"]
            memos.append(o["memo"])
        elif o.get("customer"):
            role, to_wallet = "refund to another address of the same wallet", to_wallet + o["value"]
            memos.append(o["memo"])
        elif o.get("provider_own"):
            role = "provider's change"
        elif o["rcv"] is not None:
            role = "paid to someone else"
            elsewhere.append((i, o))
        else:
            role = "unreadable"
        who = addr if o["rcv"] is not None and o["rcv"] in want else (_display(*o["rcv"], net) if o["rcv"] else None)
        rep.outputs.append({"n": i, "pool": o["pool"], "value_zat": o["value"], "address": who,
                            "memo_text": _memo_text(o["memo"]) if o["memo"] is not None else None,
                            "opened_with": o["by"], "role": role})
    if any(o["role"] == "unreadable" for o in rep.outputs):
        rep.warnings.append(("UNREADABLE_OUTPUTS", f"{sum(o['role'] == 'unreadable' for o in rep.outputs)} output(s)"))
    if tx.sapling_outs and keys.sapling_ivk is None:
        rep.warnings.append(("SAPLING_NO_KEY", f"{len(tx.sapling_outs)} Sapling output(s); give the full UFVK of the "
                                               "receiving wallet"))
    if not tx.tin:
        rep.fee_zat = tx.shielded_balance - sum(v for v, *_x in tx.tout)
    rep.to_requested_address_zat, rep.received_zat = to_req, to_req + to_wallet

    received = rep.received_zat
    if to_wallet:
        rep.warnings.append(("OTHER_ADDRESS_SAME_WALLET", f"{_zec(to_wallet)} ZEC"))
    if received and elsewhere:
        rep.warnings.append(("PAID_ELSEWHERE_TOO", ", ".join(f"{_zec(o['value'])} ZEC to {_short(_display(*o['rcv'], net))}"
                                                             for _i, o in elsewhere)))
    if p.memo is not None and memos:
        want_memo = p.memo.ljust(MEMO_SIZE, b"\x00")
        if not any(m == want_memo for m in memos if m is not None):
            got = [m for m in memos if m is not None]
            if all(not m or m[0] == 0xF6 for m in got):
                rep.warnings.append(("MEMO_MISSING", ""))
            else:
                rep.warnings.append(("MEMO_MISMATCH", repr(next((_memo_text(m) for m in got if _memo_text(m)), "binary"))[:60]))
    if p.amount_zat is None and received:
        rep.warnings.append(("AMOUNT_NOT_IN_REQUEST", f"{_zec(received)} ZEC arrived"))

    # the verdict the transaction has once confirmed
    if not received and elsewhere:
        final = WRONG_ADDRESS
        paid = ", ".join(f"{_zec(o['value'])} ZEC to {_display(*o['rcv'], net)}" for _i, o in elsewhere)
        rep.reason = f"nothing reaches this key; the transaction pays {paid}"
        rep.next_step = "the refund went to the wrong address: keep the case open"
        rep.ask_provider = [f"why the refund was sent to {_display(*elsewhere[0][1]['rcv'], net)} and not to the "
                            f"refund address on the request, {addr}",
                            "the refund address they have on file for this order (a screenshot or export)",
                            f"a new refund of {_zec(p.amount_zat) + ' ZEC' if p.amount_zat else 'the owed amount'} "
                            f"to {addr}, and its txid"]
    elif not received:
        final = NOT_FOUND
        rep.reason = "the transaction exists but pays nothing this viewing key can read"
        rep.next_step = "the refund is not in this wallet: keep the case open"
        rep.ask_provider = [f"the address they paid in {txid or 'this transaction'}; the refund address on the request is {addr}",
                            "their outgoing viewing key, or a payment disclosure, for this transaction: it shows where a "
                            "shielded output went (zip321 refund-check --provider-ufvk)",
                            "if the txid is of another order: the txid of this refund"]
    elif p.amount_zat is not None and received < p.amount_zat:
        final = SHORT
        miss = p.amount_zat - received
        rep.difference_zat = -miss
        pct = f"{100 * miss / p.amount_zat:.1f} %"
        rep.reason = f"{_zec(received)} ZEC of {_zec(p.amount_zat)} ZEC arrived: {_zec(miss)} ZEC ({pct}) missing"
        rep.next_step = "partly refunded: keep the case open for the difference"
        fee_note = (f" (the transaction's own fee is {_zec(rep.fee_zat)} ZEC" + (": the same amount, so the network fee was "
                    "probably deducted from the refund)" if rep.fee_zat == miss else ")")) if rep.fee_zat is not None else ""
        rep.ask_provider = [f"why {_zec(miss)} ZEC was deducted{fee_note}; which fee or rate their terms allow",
                            f"the missing {_zec(miss)} ZEC to {addr}" + (f" with memo {rep.request['memo']!r}" if p.memo else "")
                            + ", and its txid"]
    else:
        final = REFUNDED
        rep.reason = f"{_zec(received)} ZEC arrived" + (" at the requested address" if not to_wallet else "")
        rep.next_step = "close the case; keep the txid, the block height and this report"
        if p.amount_zat is not None and received > p.amount_zat:
            over = received - p.amount_zat
            rep.difference_zat = over
            rep.warnings.append(("OVERPAID", f"{_zec(over)} ZEC more than requested"))
            rep.ask_provider = [f"they sent {_zec(over)} ZEC more than the request: confirm whether it should be returned, and to which address"]
        if any(c in ("MEMO_MISMATCH", "MEMO_MISSING") for c, _d in rep.warnings):
            rep.ask_provider.append("confirm this transaction is the refund of this order: the memo does not match the request")

    if confirmations < min_confirmations:
        if tx.expiry_height and tip is not None and confirmations == 0 and tip >= tx.expiry_height:
            rep.verdict = NOT_FOUND
            rep.reason = f"the transaction expired unmined at height {tx.expiry_height} (tip {tip}): it can never be mined"
            rep.next_step = "the refund did not happen: ask for a new one"
            rep.ask_provider = ["send the refund again: the first transaction expired without being mined", "the new txid"]
            return rep
        rep.verdict, rep.expected = PENDING, final
        left = min_confirmations - confirmations
        expiry = f"; if it is not mined by height {tx.expiry_height}, it expires" if tx.expiry_height and confirmations == 0 else ""
        rep.next_step = f"wait about {left} block(s) (~{left * BLOCK_SECONDS // 60 + 1} min) and check again{expiry}"
        rep.reason = ("in the mempool, not yet mined" if confirmations == 0 else
                      f"{confirmations} of {min_confirmations} confirmations") + f"; so far: {rep.reason}"
        return rep
    rep.verdict = final
    return rep


# ---------------------------------------------------------------- fetching


def fetch(txid: str, host: str = "testnet.zec.rocks", port: int = 443, tls: bool = True, timeout: float = 15.0,
          call=None) -> tuple[str | None, int | None, int]:
    """(raw hex or None if not found, height (0 = mempool), tip) from lightwalletd. Read-only: only the txid is sent."""
    from .monitor import RPC, ProbeError, get_latest_block, grpc_call, pb_fields, tx_filter

    call = call or grpc_call
    tip = get_latest_block(host, port, timeout, tls, call=call)["height"]
    try:
        f = pb_fields(call(host, port, RPC + "GetTransaction", tx_filter(txid), timeout, tls))
    except ProbeError as exc:
        if "not a gRPC message" in str(exc):  # a trailers-only reply: lightwalletd's NotFound
            return None, None, tip
        raise
    data = f.get(1, [b""])[0]
    if not data:
        return None, None, tip
    height = f.get(2, [0])[0]
    if height >= 2 ** 63:  # some servers send -1 (as uint64) for a mempool transaction
        height = 0
    return data.hex(), height, tip


DEFAULT_LIGHTWALLETD = {"test": ("testnet.zec.rocks", 443), "main": ("zec.rocks", 443)}

__all__ = ["NOT_FOUND", "PENDING", "REFUNDED", "SHORT", "WRONG_ADDRESS", "RefundInputError", "RefundReport",
           "check_refund", "fetch"]
