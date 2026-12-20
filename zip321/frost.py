"""Check a FROST-authorized payment against the ZIP 321 request it is meant to pay.

A group of signers (FROST, t of n, RedPallas over Pallas, the ciphersuite Orchard spend authorization
uses) signs something that says what to pay. This module answers, with no Rust and no keys:

1. Does the signature verify under the group's public key? RedPallas SpendAuth verification in pure
   Python, ``[s]B == R + [c]rk`` with ``c = BLAKE2b-512("Zcash_RedPallasH", R || rk || msg)`` and, for
   re-randomized FROST, ``rk = vk + alpha * B`` (``alpha`` published with the authorization).
2. Does what was signed name this request? Either the signed message *is* a ZIP 321 URI (then address,
   amount and memo of every payment are compared), or it is the ``ashyq-qor payout authorization v1`` text
   (then only the amount and the network are bound; that text names the recipient by label, not address).
3. Does a payment row (from a viewing key: txid, height, amount, memo, optionally the address) match the
   request? An outgoing row is payment plus fee; up to ``FEE_MAX_ZAT`` above the requested amount is
   reported as the fee.
4. Optionally, live and read-only: is that txid in that block on a lightwalletd server, and does a block
   explorer give the same block hash?

Inputs it reads (no format is invented here):

* group key: ``ashyq-frost-group/1`` (the group file of ashyq-qor's ``tools/frost`` signer, built on the
  Zcash Foundation crates ``reddsa`` 0.5.1 ``frost`` feature and ``frost-core`` 0.6.0); a fund file with a
  ``frost`` key (ashyq-qor, live run 6); or a frost-core ``PublicKeyPackage`` serialized with serde to JSON:
  frost-core 0.6 fields ``signer_pubkeys`` / ``group_public`` / ``ciphersuite`` (frost-core 0.6.0
  ``src/frost/keys.rs``), frost-core 1.x / 2.x fields ``header`` {``version`` 0, ``ciphersuite``} /
  ``verifying_shares`` / ``verifying_key`` / ``min_signers`` (ZcashFoundation/frost ``frost-core/src/keys.rs``
  and ``serialization.rs``). The ciphersuite string must be ``FROST(Pallas, BLAKE2b-512)`` (reddsa
  ``src/frost/redpallas.rs``, ``const ID``). Elements are lowercase hex, as frost-core's serde writes them.
* authorization: ``ashyq-frost-auth/1`` JSON (``message_hex``, ``randomizer``, ``signature``, ``signers``), or
  a raw message file with the 64-byte signature and the 32-byte randomizer in hex, which is what a FROST
  coordinator publishes for an Orchard spend.

What this does not do: it does not recompute a transaction's sighash, so it cannot tell that the
signature is the one inside an on-chain Orchard spend. It checks an authorization *about* a payment.
The pure-Python curve code is ported from ashyq-qor ``core/frost_auth.py`` (MIT).
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import Zip321Error
from .uri import PaymentRequest, format_amount, parse

CIPHERSUITE = "FROST(Pallas, BLAKE2b-512)"
ASHYQ_GROUP = "ashyq-frost-group/1"
ASHYQ_AUTH = "ashyq-frost-auth/1"
ASHYQ_MESSAGE_HEAD = "ashyq-qor payout authorization v1"
FEE_MAX_ZAT = 50_000  # headroom for a ZIP 317 fee on a payout row (ashyq-qor infra/live.py FEE_RESERVE_ZAT)

P = 0x40000000000000000000000000000000224698FC094CF91B992D30ED00000001
Q = 0x40000000000000000000000000000000224698FC0994A8DD8C46EB2100000001
# Orchard SpendAuthSig basepoint, encoded (reddsa orchard::SpendAuth; ashyq-qor's signer prints the same)
SPENDAUTH_BASEPOINT = bytes.fromhex("63c975b884721a8d0ca1707be30c7f0c5f445f3e7c188d3b06d6f128b32355b7")
PERSONAL = b"Zcash_RedPallasH"

Point = tuple[int, int] | None


# ---- Pallas and RedPallas ----------------------------------------------------------------------------------------

def _add(a: Point, b: Point) -> Point:
    if a is None:
        return b
    if b is None:
        return a
    (x1, y1), (x2, y2) = a, b
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return None
        lam = 3 * x1 * x1 * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return x3, (lam * (x1 - x3) - y1) % P


def _mul(k: int, pt: Point) -> Point:
    out: Point = None
    k %= Q
    while k:
        if k & 1:
            out = _add(out, pt)
        pt = _add(pt, pt)
        k >>= 1
    return out


def _sqrt(a: int) -> int | None:
    """Tonelli-Shanks (p - 1 = 2^32 * t)."""
    a %= P
    if a == 0:
        return 0
    if pow(a, (P - 1) // 2, P) != 1:
        return None
    s, t = 0, P - 1
    while t % 2 == 0:
        s, t = s + 1, t // 2
    z = 2
    while pow(z, (P - 1) // 2, P) != P - 1:
        z += 1
    m, c, r, u = s, pow(z, t, P), pow(a, (t + 1) // 2, P), pow(a, t, P)
    while u != 1:
        i, uu = 0, u
        while uu != 1:
            uu, i = uu * uu % P, i + 1
        b = pow(c, 1 << (m - i - 1), P)
        m, c, r, u = i, b * b % P, r * b % P, u * b * b % P
    return r


def decode_point(buf: bytes) -> Point:
    """Pallas point from 32 bytes (x little-endian, top bit = sign of y); raises ValueError."""
    if len(buf) != 32:
        raise ValueError("a point is 32 bytes")
    sign = buf[31] >> 7
    x = int.from_bytes(buf, "little") & ((1 << 255) - 1)
    if x >= P:
        raise ValueError("x is not reduced")
    if x == 0 and sign == 0:
        return None
    y = _sqrt(x * x * x + 5)
    if y is None:
        raise ValueError("not on the curve")
    if y & 1 != sign:
        y = P - y
    if y & 1 != sign:
        raise ValueError("bad sign bit")
    return x, y


def encode_point(pt: Point) -> bytes:
    if pt is None:
        return bytes(32)
    x, y = pt
    return (x | ((y & 1) << 255)).to_bytes(32, "little")


BASE = decode_point(SPENDAUTH_BASEPOINT)


def randomize_key(vk: bytes, randomizer: bytes) -> bytes:
    """``rk = vk + alpha * B``, the key a re-randomized FROST signature (and an Orchard spend) is checked against."""
    alpha = int.from_bytes(randomizer, "little")
    if len(randomizer) != 32 or alpha >= Q:
        raise ValueError("the randomizer is not a Pallas scalar")
    return encode_point(_add(decode_point(vk), _mul(alpha, BASE)))


def verify_redpallas(vk: bytes, msg: bytes, sig: bytes) -> bool:
    """RedPallas SpendAuth verification: ``[s]B == R + [c]vk``, ``c = H*(R || vk || msg)``."""
    try:
        if len(sig) != 64:
            return False
        a = decode_point(vk)
        r = decode_point(sig[:32])
        s = int.from_bytes(sig[32:], "little")
        if a is None or r is None or s >= Q:
            return False
        h = hashlib.blake2b(sig[:32] + vk + msg, digest_size=64, person=PERSONAL).digest()
        c = int.from_bytes(h, "little") % Q
        return _mul(s, BASE) == _add(r, _mul(c, a))
    except ValueError:
        return False


# ---- reading the group and the authorization ---------------------------------------------------------------------

@dataclass
class Group:
    vk: bytes
    threshold: int | None
    n: int | None
    source: str
    shares: dict[int, bytes] = field(default_factory=dict)


@dataclass
class Authorization:
    message: bytes
    signature: bytes
    randomizer: bytes | None
    signers: list[int] | None = None
    group_vk: bytes | None = None
    source: str = ""

    @property
    def auth_id(self) -> str:
        """sha256 of the signature, first 16 hex: the ``FROST:<id>`` word ashyq-qor writes in a payout memo."""
        return hashlib.sha256(self.signature).hexdigest()[:16]


class FormatError(ValueError):
    pass


def _hex(v: Any, n: int, what: str) -> bytes:
    if not isinstance(v, str) or not re.fullmatch(r"[0-9a-fA-F]*", v):
        raise FormatError(f"{what}: expected hex")
    b = bytes.fromhex(v)
    if len(b) != n:
        raise FormatError(f"{what}: expected {n} bytes, got {len(b)}")
    return b


def _identifier(key: str) -> int:
    """A frost-core Identifier key: a decimal number (ashyq) or a 32-byte little-endian scalar in hex (serde)."""
    if key.isdigit() and len(key) < 64:
        return int(key)
    return int.from_bytes(_hex(key, 32, "identifier"), "little")


def _check_suite(suite: Any) -> None:
    if suite != CIPHERSUITE:
        raise FormatError(f"ciphersuite {suite!r} is not {CIPHERSUITE!r} (RedPallas)")


def load_group(doc: dict) -> Group:
    """Group public key from any of the supported documents (see the module docstring)."""
    if isinstance(doc.get("frost"), dict) and "group" in doc["frost"]:
        return load_group(doc["frost"]["group"])
    if doc.get("format") == ASHYQ_GROUP:
        _check_suite(doc.get("ciphersuite"))
        shares = {int(k): _hex(v, 32, f"verifying share {k}") for k, v in (doc.get("verifying_shares") or {}).items()}
        return Group(_hex(doc.get("group_vk"), 32, "group_vk"), doc.get("threshold"), doc.get("n"), ASHYQ_GROUP, shares)
    if "header" in doc and "verifying_key" in doc:  # frost-core 1.x / 2.x PublicKeyPackage
        head = doc["header"]
        if not isinstance(head, dict) or head.get("version") != 0:
            raise FormatError("frost-core PublicKeyPackage: header.version must be 0")
        _check_suite(head.get("ciphersuite"))
        shares = {_identifier(k): _hex(v, 32, "verifying share") for k, v in (doc.get("verifying_shares") or {}).items()}
        return Group(_hex(doc["verifying_key"], 32, "verifying_key"), doc.get("min_signers"), len(shares) or None,
                     "frost-core PublicKeyPackage (1.x/2.x serde)", shares)
    if "group_public" in doc and "signer_pubkeys" in doc:  # frost-core 0.6 PublicKeyPackage
        _check_suite(doc.get("ciphersuite"))
        shares = {_identifier(k): _hex(v, 32, "verifying share") for k, v in (doc.get("signer_pubkeys") or {}).items()}
        return Group(_hex(doc["group_public"], 32, "group_public"), None, len(shares) or None,
                     "frost-core PublicKeyPackage (0.6 serde)", shares)
    raise FormatError("not a FROST group: expected ashyq-frost-group/1, a fund file with 'frost', "
                      "or a frost-core PublicKeyPackage (JSON)")


def load_authorizations(doc: dict) -> list[Authorization]:
    """Every ashyq-frost-auth/1 in ``doc``: the document itself, or the ``frost.authorizations`` of a fund file."""
    if isinstance(doc.get("frost"), dict):
        items = doc["frost"].get("authorizations") or []
    elif doc.get("format") == ASHYQ_AUTH:
        items = [doc]
    else:
        raise FormatError("not a FROST authorization: expected ashyq-frost-auth/1 or a fund file with 'frost'")
    out = []
    for a in items:
        if a.get("format") != ASHYQ_AUTH:
            raise FormatError(f"authorization format {a.get('format')!r} is not {ASHYQ_AUTH}")
        _check_suite(a.get("ciphersuite", CIPHERSUITE))
        rnd = a.get("randomizer")
        msg_hex = a.get("message_hex")
        if not isinstance(msg_hex, str):
            raise FormatError("authorization: message_hex missing")
        out.append(Authorization(bytes.fromhex(msg_hex), _hex(a.get("signature"), 64, "signature"),
                                 _hex(rnd, 32, "randomizer") if rnd else None, a.get("signers"),
                                 _hex(a["group_vk"], 32, "group_vk") if a.get("group_vk") else None, ASHYQ_AUTH))
    return out


def raw_authorization(message: bytes, signature_hex: str, randomizer_hex: str | None) -> Authorization:
    sig = signature_hex.strip().strip('"')
    return Authorization(message, _hex(sig, 64, "signature"),
                         _hex(randomizer_hex.strip(), 32, "randomizer") if randomizer_hex else None, source="raw")


def read_json(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---- the check ---------------------------------------------------------------------------------------------------

@dataclass
class Line:
    status: str  # PASS FAIL WARN INFO
    what: str
    detail: str


@dataclass
class Report:
    lines: list[Line] = field(default_factory=list)

    def add(self, status: str, what: str, detail: str) -> None:
        self.lines.append(Line(status, what, detail))

    @property
    def ok(self) -> bool:
        return not any(x.status == "FAIL" for x in self.lines)

    def to_json(self) -> dict:
        return {"ok": self.ok, "checks": [x.__dict__ for x in self.lines]}

    def format(self) -> str:
        out = [f"  {x.status:4}  {x.what}: {x.detail}" for x in self.lines]
        fails = sum(x.status == "FAIL" for x in self.lines)
        warns = sum(x.status == "WARN" for x in self.lines)
        out.append(("PASS" if self.ok else "FAIL") + f": {len(self.lines) - fails - warns} passed or noted, "
                   f"{fails} failed, {warns} not checkable")
        return "\n".join(out)


def parse_ashyq_message(msg: bytes) -> dict[str, str]:
    lines = msg.decode("utf-8", "replace").rstrip("\n").split("\n")
    if not lines or lines[0] != ASHYQ_MESSAGE_HEAD:
        return {}
    return dict(ln.split(": ", 1) for ln in lines[1:] if ": " in ln)


def _zec(zat: int) -> str:
    return format_amount(zat) + " ZEC"


def check_signature(rep: Report, group: Group, auth: Authorization) -> None:
    if auth.group_vk is not None and auth.group_vk != group.vk:
        rep.add("FAIL", "group key", f"the authorization names group {auth.group_vk.hex()[:16]}…, "
                f"the group file is {group.vk.hex()[:16]}…")
        return
    key = group.vk
    try:
        if auth.randomizer is not None:
            key = randomize_key(group.vk, auth.randomizer)
    except ValueError as exc:
        rep.add("FAIL", "signature", f"bad randomizer: {exc}")
        return
    how = "rk = group key + randomizer·B" if auth.randomizer is not None else "the group key itself"
    if verify_redpallas(key, auth.message, auth.signature):
        rep.add("PASS", "signature", f"RedPallas signature verifies under {how} (group {group.vk.hex()[:16]}…, "
                f"from {group.source})")
    else:
        rep.add("FAIL", "signature", f"does not verify under {how}: not made by the group's threshold of shares, "
                "or the message or randomizer was changed")
    if group.threshold and auth.signers is not None:
        named = len(set(auth.signers))
        rep.add("INFO", "signers", f"the authorization lists {named} signer(s) {sorted(set(auth.signers))}, the group "
                f"needs {group.threshold} of {group.n}; the signature above is what proves the threshold, not this list")


def _payments_equal(a, b) -> list[str]:
    diffs = []
    if a.address != b.address:
        diffs.append("address")
    if a.amount_zat != b.amount_zat:
        diffs.append("amount")
    if (a.memo or b"") != (b.memo or b""):
        diffs.append("memo")
    return diffs


def check_binding(rep: Report, auth: Authorization, req: PaymentRequest, request_uri: str) -> None:
    """Does the signed message name this request?"""
    text = auth.message.decode("utf-8", "replace")
    if text.strip().startswith("zcash:"):
        if text.strip() == request_uri.strip():
            rep.add("PASS", "signed request", "the signed message is this ZIP 321 request, byte for byte: address, "
                    "amount and memo of every payment are bound")
            return
        try:
            signed = parse(text.strip())
        except Zip321Error as exc:
            rep.add("FAIL", "signed request", f"the signed message is not a valid ZIP 321 URI ({exc.code})")
            return
        if len(signed.payments) != len(req.payments):
            rep.add("FAIL", "signed request", f"signed {len(signed.payments)} payment(s), the request has {len(req.payments)}")
            return
        diffs = {i: _payments_equal(s, r) for i, (s, r) in enumerate(zip(signed.payments, req.payments))}
        bad = {i: d for i, d in diffs.items() if d}
        if bad:
            rep.add("FAIL", "signed request", "the signers approved another payment: " + "; ".join(
                f"payment {i}: {', '.join(d)} differ" for i, d in bad.items()))
        else:
            rep.add("PASS", "signed request", "the signed URI is written differently but names the same payments "
                    "(address, amount, memo)")
        return
    fields = parse_ashyq_message(auth.message)
    if fields:
        if len(req.payments) != 1:
            rep.add("FAIL", "signed payout", f"the payout text names one amount, the request has {len(req.payments)} payments")
            return
        p = req.payments[0]
        try:
            amount = int(fields.get("amount_zat", ""))
        except ValueError:
            rep.add("FAIL", "signed payout", "no amount_zat line in the signed text")
            return
        if p.amount_zat == amount:
            rep.add("PASS", "signed amount", f"the signed payout is {amount} zat, the request asks {_zec(amount)}")
        else:
            rep.add("FAIL", "signed amount", f"the signers approved {amount} zat, the request asks "
                    f"{p.amount_zat if p.amount_zat is not None else 'no amount'} zat")
        net = fields.get("network")
        want = {"main": "mainnet", "test": "testnet", "regtest": "regtest"}.get(req.network or "", req.network)
        if net and want and net != want:
            rep.add("FAIL", "signed network", f"signed for {net}, the request's address is {want}")
        elif net:
            rep.add("PASS", "signed network", f"{net}")
        label = fields.get("recipient")
        rep.add("WARN", "signed recipient", f"the payout text names the recipient by label ({label!r}), not by "
                "address: the address in the request is not bound by this signature")
        return
    rep.add("FAIL", "signed message", "the signed message is neither a ZIP 321 URI nor a payout text this tool "
            "reads: nothing ties the signature to this request")


@dataclass
class Expected:
    """What the payment row must show: from the ZIP 321 request, or, with no request, from what was signed."""
    address: str | None
    amount_zat: int | None
    memo: bytes | None
    source: str


def expected_from(req: PaymentRequest | None, auth: Authorization) -> Expected | str:
    """The single payment a row is checked against, or the reason there is none."""
    if req is not None:
        if len(req.payments) != 1:
            return f"a row is one output, the request has {len(req.payments)} payments"
        p = req.payments[0]
        return Expected(p.address, p.amount_zat, p.memo, "requested")
    fields = parse_ashyq_message(auth.message)
    if fields:
        try:
            return Expected(None, int(fields.get("amount_zat", "")), None, "signed")
        except ValueError:
            return "no amount_zat line in the signed text"
    return "no request given and the signed message is not one this tool reads"


def check_row(rep: Report, auth: Authorization, exp: Expected, row: dict) -> None:
    """One payment row (what a viewing key shows) against the expected payment."""
    word = exp.source
    amount, direction = int(row["amount_zat"]), row.get("direction", "out")
    if exp.amount_zat is None:
        rep.add("WARN", "amount", f"no amount {word}")
    elif amount == exp.amount_zat:
        rep.add("PASS", "amount", f"paid {_zec(amount)} = {word}")
    elif direction == "out" and 0 < amount - exp.amount_zat <= FEE_MAX_ZAT:
        rep.add("PASS", "amount", f"outgoing row {amount} zat = {word} {exp.amount_zat} + fee {amount - exp.amount_zat} "
                f"zat (a viewing key shows a payment as amount plus fee; at most {FEE_MAX_ZAT} zat accepted as fee)")
    else:
        rep.add("FAIL", "amount", f"paid {amount} zat, {word} {exp.amount_zat} zat")
    memo = row.get("memo_raw")
    if exp.memo is None:
        rep.add("INFO", "memo", f"no memo {word}" + (f"; on chain {memo!r}" if memo else ""))
    elif memo is None:
        rep.add("WARN", "memo", "the row carries no memo text")
    elif memo.encode("utf-8") == exp.memo.rstrip(b"\x00"):
        rep.add("PASS", "memo", f"on chain byte for byte as {word} ({len(exp.memo)} bytes)")
    else:
        rep.add("FAIL", "memo", f"on chain {memo!r}, {word} {exp.memo.decode('utf-8', 'replace')!r}")
    m = re.search(r"FROST:([0-9a-f]{16})", memo or "")
    if m:
        if m.group(1) == auth.auth_id:
            rep.add("PASS", "memo names the authorization", f"FROST:{m.group(1)} = sha256(signature)[:16]")
        else:
            rep.add("FAIL", "memo names the authorization", f"FROST:{m.group(1)} is another authorization "
                    f"(this one is FROST:{auth.auth_id})")
    addr = row.get("address")
    if exp.address is None:
        rep.add("WARN", "address", "no address to compare: the signed payout names its recipient by label"
                + ("" if addr else ", and the row has none"))
    elif addr is None:
        rep.add("WARN", "address", "the row has no address (a shielded payment's recipient is not in the payer's "
                "viewing-key row unless its wallet exports it): not checked")
    elif addr == exp.address:
        rep.add("PASS", "address", f"paid to the {word} address")
    else:
        rep.add("FAIL", "address", f"paid to {addr[:20]}…, {word} {exp.address[:20]}…")


# ---- live, read-only ---------------------------------------------------------------------------------------------

def check_chain(rep: Report, row: dict, endpoint=None, explorer: str | None = None, timeout: float = 15.0,
                call=None, fetch=None, fee: int | None = None) -> None:
    """Is the row's txid in its block on a lightwalletd server, and does an explorer agree on that block's hash?"""
    from . import monitor

    txid, height = row["txid"], row.get("block_height")
    lwd_hash = None
    if endpoint is not None:
        try:
            got = monitor.get_transaction(endpoint.host, endpoint.port, txid, timeout, endpoint.tls, call=call)
            if height is not None and got["height"] != int(height):
                rep.add("FAIL", "on chain", f"{endpoint.name}: tx {txid[:16]}… is at height {got['height']}, the row "
                        f"says {height}")
            else:
                blk = monitor.get_block(endpoint.host, endpoint.port, got["height"], timeout, endpoint.tls, call=call)
                lwd_hash = blk["hash"]
                inside = txid in blk["txids"]
                rep.add("PASS" if inside else "FAIL", "on chain",
                        f"{endpoint.name}: tx {txid[:16]}… ({got['size']} bytes) in block {got['height']} "
                        f"{blk['hash'][:16]}…" + ("" if inside else ", but not in that block's transaction list"))
        except (OSError, monitor.ProbeError, ValueError) as exc:
            rep.add("FAIL", "on chain", f"{endpoint.name}: {type(exc).__name__}: {exc}")
    if explorer:
        url = explorer.format(txid=txid, height=height)
        try:
            doc = (fetch or _fetch_json)(url, timeout)
            exp_hash = doc.get("hash") or doc.get("blockHash")
            exp_height = doc.get("height") or doc.get("blockHeight")
            if lwd_hash and exp_hash and exp_hash != lwd_hash:
                rep.add("FAIL", "second source", f"{url}: block hash {exp_hash[:16]}… differs from the server's")
            elif exp_hash:
                rep.add("PASS", "second source", f"{url.split('/')[2]}: block {exp_height} hash {exp_hash[:16]}…"
                        + (" = the server's" if lwd_hash else ""))
            else:
                rep.add("WARN", "second source", f"{url}: no block hash in the reply")
            vb = doc.get("valueBalanceZat")
            if fee is not None and vb is not None:
                if int(vb) == fee:
                    rep.add("PASS", "fee on chain", f"the transaction's value balance is {vb} zat = the fee: nothing "
                            "left the shielded pools but the fee")
                else:
                    rep.add("INFO", "fee on chain", f"value balance {vb} zat, fee from the row {fee} zat (they differ "
                            "when value also moves to or from a transparent output)")
        except (OSError, ValueError) as exc:
            rep.add("WARN", "second source", f"{url}: {type(exc).__name__}: {exc}")


def _fetch_json(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "zip321-kit", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - https URL given by the user
        return json.loads(r.read().decode("utf-8"))


def find_row(rows: list[dict], auth: Authorization, txid: str | None) -> dict | None:
    if txid:
        return next((r for r in rows if r.get("txid") == txid), None)
    word = f"FROST:{auth.auth_id}"
    return next((r for r in rows if word in (r.get("memo_raw") or "")), None)


def run(request_uri: str | None, group: Group, auth: Authorization, row: dict | None = None, endpoint=None,
        explorer: str | None = None, timeout: float = 15.0) -> Report:
    """All checks. With no ``request_uri``: a signed ZIP 321 URI is itself the request; a signed payout text
    gives the amount only."""
    rep = Report()
    signed_text = auth.message.decode("utf-8", "replace").strip()
    if request_uri is None and signed_text.startswith("zcash:"):
        request_uri = signed_text
        rep.add("INFO", "request", "none given: the signed message is a ZIP 321 URI and is used as the request")
    req = None
    if request_uri is not None:
        try:
            req = parse(request_uri)
        except Zip321Error as exc:
            rep.add("FAIL", "request", f"not a valid ZIP 321 URI: {exc.code}: {exc.detail}")
            return rep
        rep.add("INFO", "request", f"{len(req.payments)} payment(s), {req.network or 'mixed'} network, total "
                f"{_zec(req.total_zat)}")
    else:
        rep.add("INFO", "request", "none given: the row is checked against the signed payout (amount only)")
    check_signature(rep, group, auth)
    if req is not None:
        check_binding(rep, auth, req, request_uri)
    if row is not None:
        rep.add("INFO", "row", f"tx {row['txid']} block {row.get('block_height')} {row.get('direction', '?')} "
                f"{row['amount_zat']} zat")
        exp = expected_from(req, auth)
        fee = None
        if isinstance(exp, str):
            rep.add("FAIL", "payment", exp)
        else:
            check_row(rep, auth, exp, row)
            if row.get("direction") == "out" and exp.amount_zat is not None:
                diff = int(row["amount_zat"]) - exp.amount_zat
                fee = diff if 0 < diff <= FEE_MAX_ZAT else None
        if endpoint is not None or explorer:
            check_chain(rep, row, endpoint, explorer, timeout, fee=fee)
    return rep


__all__ = ["Authorization", "CIPHERSUITE", "FormatError", "Group", "Report", "check_binding", "check_chain",
           "check_row", "check_signature", "Expected", "expected_from", "find_row", "load_authorizations", "load_group", "randomize_key",
           "raw_authorization", "run", "verify_redpallas"]
