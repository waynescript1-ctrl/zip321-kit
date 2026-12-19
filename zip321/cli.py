"""Command line: python -m zip321 {make,qr,parse,lint,check-invoice,address,conformance,adapter}."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import conformance
from .address import decode_address
from .errors import Zip321Error
from .lint import LANGS, format_report, lint
from .qr import qr_filename, qr_png, qr_svg, qr_terminal
from .shielded import shielded_only_issues
from .uri import Payment, build, parse, parse_amount

SHIELDED_HELP = "refuse transparent recipients and Unified Addresses with a transparent receiver (ZIP 316)"
PNG_HELP = "write the QR as PNG (no Pillow needed); without a file name: zcash-payment-<hash>.png"


def adapter_output(uri: str, network: str | None = None, skip_address_check: bool = False) -> dict:
    try:
        req = parse(uri, network=network or None, check_addresses=not skip_address_check)
    except Zip321Error as exc:
        return {"ok": False, "error": exc.code, "param": exc.param, "detail": exc.detail}
    out = req.to_json()
    for p in out["payments"]:
        p.pop("address_info", None)
    return out


def _cmd_adapter(args) -> int:
    uri = sys.stdin.buffer.read().decode("utf-8").strip("\r\n")
    out = adapter_output(uri, os.environ.get("ZIP321_NETWORK"), os.environ.get("ZIP321_SKIP_ADDRESS_CHECK") == "1")
    print(json.dumps(out, ensure_ascii=False))
    return 0


def _fail(exc: Zip321Error) -> int:
    print(f"error: {exc.code}" + (f" in '{exc.param}'" if exc.param else ""), file=sys.stderr)
    print(f"  {exc.explanation}", file=sys.stderr)
    if exc.detail:
        print(f"  detail: {exc.detail}", file=sys.stderr)
    return 1


def _shielded_refused(req) -> bool:
    """Print every non-shielded recipient to stderr; True if there is any."""
    issues = shielded_only_issues(req)
    for i in issues:
        print(f"shielded-only: {i.code} {i.message}", file=sys.stderr)
    return bool(issues)


def _write_png(uri: str, target: str, ecc: str) -> None:
    path = target or qr_filename(uri, "png")
    Path(path).write_bytes(qr_png(uri, ecc))
    print(f"QR saved to {path}", file=sys.stderr)


def _cmd_qr(args) -> int:
    try:
        req = parse(args.uri, network=args.network, check_addresses=not args.no_address_check)
        if args.shielded_only and _shielded_refused(req):
            return 1
    except Zip321Error as exc:
        return _fail(exc)
    wrote = False
    if args.png is not None:
        _write_png(args.uri, args.png, args.ecc)
        wrote = True
    if args.svg is not None:
        path = args.svg or qr_filename(args.uri, "svg")
        Path(path).write_text(qr_svg(args.uri, args.ecc), encoding="utf-8")
        print(f"QR saved to {path}", file=sys.stderr)
        wrote = True
    if args.terminal or not wrote:
        print(qr_terminal(args.uri, args.ecc))
    return 0


def _cmd_make(args) -> int:
    try:
        memo = None
        if args.memo is not None:
            memo = args.memo.encode("utf-8")
        elif args.memo_hex is not None:
            memo = bytes.fromhex(args.memo_hex)
        p = Payment(
            address=args.to,
            amount_zat=None if args.amount is None else parse_amount(args.amount),
            memo=memo,
            label=args.label,
            message=args.message,
        )
        uri = build(p, network=args.network)
        if args.shielded_only and _shielded_refused(parse(uri)):
            return 1
    except Zip321Error as exc:
        return _fail(exc)
    print(uri)
    if args.terminal:
        print(qr_terminal(uri, args.ecc))
    if args.png is not None:
        _write_png(uri, args.png, args.ecc)
    svg = qr_svg(uri, args.ecc)
    if args.svg and args.svg != "-":
        Path(args.svg).write_text(svg, encoding="utf-8")
        print(f"QR saved to {args.svg}", file=sys.stderr)
    elif not (args.terminal or args.png is not None) or args.svg == "-":
        sys.stdout.write(svg)
    if memo is not None:
        print("note: the memo is readable by anyone who sees this link or QR code.", file=sys.stderr)
    return 0


def _cmd_parse(args) -> int:
    try:
        req = parse(args.uri, network=args.network, check_addresses=not args.no_address_check)
    except Zip321Error as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": exc.code, "param": exc.param, "detail": exc.detail}))
            return 1
        return _fail(exc)
    issues = []
    if args.shielded_only:
        try:
            issues = shielded_only_issues(req)
        except Zip321Error as exc:
            return _fail(exc)
    if args.json:
        out = req.to_json()
        if args.shielded_only:
            out["shielded_only"] = {"ok": not issues, "issues": [i.to_json() for i in issues]}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1 if issues else 0
    for i in issues:
        print(f"shielded-only: {i.code} {i.message}", file=sys.stderr)
    print(f"valid ZIP 321 request, {len(req.payments)} payment(s)")
    for p in req.payments:
        kind = f"{p.info.kind}/{p.info.network}" if p.info else "unchecked"
        print(f"- payment {p.index}: {p.address} ({kind})")
        if p.amount_zat is not None:
            print(f"    amount : {p.amount_zec} ZEC ({p.amount_zat} zatoshi)")
        if p.asset is not None:
            print(f"    asset  : {p.asset.value} units of {p.asset.asset_id.hex()[:16]}...")
        if p.memo is not None:
            try:
                shown = repr(p.memo.decode("utf-8"))
            except UnicodeDecodeError:
                shown = "0x" + p.memo.hex()
            print(f"    memo   : {shown} ({len(p.memo)} bytes)")
        if p.label is not None:
            print(f"    label  : {p.label!r}")
        if p.message is not None:
            print(f"    message: {p.message!r}")
        for k, v in p.other.items():
            print(f"    ignored: {k}={v!r}")
    if issues:
        print(f"shielded-only: {len(issues)} of {len(req.payments)} recipient(s) not fully shielded")
        return 1
    return 0


def _cmd_lint(args) -> int:
    report = lint(args.uri, network=args.network)
    if args.json:
        print(json.dumps(report.to_json(args.lang), ensure_ascii=False, indent=2))
    else:
        print(format_report(report, args.lang))
    return 0 if report.ok else 1


def _cmd_check_invoice(args) -> int:
    from .invoice import InvoiceError, check_invoice, format_report

    try:
        text = sys.stdin.read() if args.invoice == "-" else Path(args.invoice).read_text(encoding="utf-8-sig")
        report = check_invoice(args.uri, text)
    except (InvoiceError, OSError) as exc:
        print(f"invoice error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report.to_json(args.lang), ensure_ascii=False, indent=2))
    else:
        print(format_report(report, args.lang))
    return 0 if report.ok else 1


def _cmd_address(args) -> int:
    try:
        info = decode_address(args.address)
    except Zip321Error as exc:
        return _fail(exc)
    print(json.dumps(info.to_json(), indent=2))
    return 0


def _cmd_conformance(args) -> int:
    doc = conformance.load_vectors(args.vectors)
    skip = [] if args.include_placeholders else list(conformance.DEFAULT_SKIP)
    skip += args.skip_tag or []
    vectors, skipped = conformance.select(doc["vectors"], skip, args.only_tag or (), args.id or ())
    if args.list:
        for v in vectors:
            print(f"{v['id']:40} {'valid  ' if v['valid'] else 'INVALID'} {v['uri'][:90]}")
        return 0
    cmd = " ".join(args.command) if args.command else None
    report = conformance.run(cmd, vectors, jobs=args.jobs, strict_codes=args.strict_codes)
    report.skipped = skipped
    if args.json:
        print(json.dumps(report.to_json(), indent=2, ensure_ascii=False))
    else:
        for o in report.failed:
            print(f"FAIL {o.vector['id']}: {o.reason}")
            print(f"     uri: {o.vector['uri']}")
            print(f"     why: {o.vector.get('why', '')}")
        agree, rated = report.code_stats
        target = cmd or "built-in zip321 parser"
        print(f"\n{target}")
        print(f"passed {report.passed}/{len(report.outcomes)}, failed {len(report.failed)}, skipped {len(skipped)}")
        if rated:
            print(f"error codes identical to the vectors: {agree}/{rated} (informational)")
    return 0 if not report.failed else 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="python -m zip321", description="ZIP 321 payment request toolkit")
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("make", help="build a payment URI and its QR code")
    m.add_argument("--to", required=True, help="recipient Zcash address")
    m.add_argument("--amount", help="amount in ZEC, e.g. 0.1")
    g = m.add_mutually_exclusive_group()
    g.add_argument("--memo", help="memo text (UTF-8, at most 512 bytes; shielded addresses only)")
    g.add_argument("--memo-hex", help="memo as hex bytes")
    m.add_argument("--label", help="name of the recipient")
    m.add_argument("--message", help="message shown to the payer")
    m.add_argument("--network", choices=["main", "test", "regtest"], help="reject addresses for other networks")
    m.add_argument("--svg", help="write the QR as SVG to this file ('-' = stdout, the default)")
    m.add_argument("--png", nargs="?", const="", metavar="FILE", help=PNG_HELP)
    m.add_argument("--terminal", action="store_true", help="also draw the QR in the terminal")
    m.add_argument("--ecc", choices=list("LMQH"), default="M", help="QR error correction level")
    m.add_argument("--shielded-only", action="store_true", help=SHIELDED_HELP)
    m.set_defaults(func=_cmd_make)

    q = sub.add_parser("qr", help="validate a payment URI and write its QR code (PNG, SVG or terminal)")
    q.add_argument("uri")
    q.add_argument("--png", nargs="?", const="", metavar="FILE", help=PNG_HELP)
    q.add_argument("--svg", nargs="?", const="", metavar="FILE", help="write the QR as SVG; without a file name: zcash-payment-<hash>.svg")
    q.add_argument("--terminal", action="store_true", help="draw the QR in the terminal (the default when no file is written)")
    q.add_argument("--ecc", choices=list("LMQH"), default="M", help="QR error correction level")
    q.add_argument("--network", choices=["main", "test", "regtest"])
    q.add_argument("--no-address-check", action="store_true", help="check URI syntax only")
    q.add_argument("--shielded-only", action="store_true", help=SHIELDED_HELP)
    q.set_defaults(func=_cmd_qr)

    p = sub.add_parser("parse", help="validate and explain a payment URI")
    p.add_argument("uri")
    p.add_argument("--network", choices=["main", "test", "regtest"])
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-address-check", action="store_true", help="check URI syntax only")
    p.add_argument("--shielded-only", action="store_true", help=SHIELDED_HELP + "; exit 1 if any")
    p.set_defaults(func=_cmd_parse)

    lt = sub.add_parser("lint", help="list every problem in a payment URI, with the ZIP 321 section (en/ru/kk)")
    lt.add_argument("uri")
    lt.add_argument("--lang", choices=list(LANGS), default="en", help="language of the explanations")
    lt.add_argument("--network", choices=["main", "test", "regtest"])
    lt.add_argument("--json", action="store_true")
    lt.set_defaults(func=_cmd_lint)

    ci = sub.add_parser(
        "check-invoice",
        help="compare a payment URI with a trusted invoice (JSON); exit 1 on any difference",
        description="Exit codes: 0 the link matches the invoice, 1 it differs (or is invalid), 2 the invoice is unusable.",
    )
    ci.add_argument("uri")
    ci.add_argument("--invoice", required=True, help="invoice JSON file ('-' = stdin); see zip321/invoice.py for the format")
    ci.add_argument("--lang", choices=list(LANGS), default="en")
    ci.add_argument("--json", action="store_true")
    ci.set_defaults(func=_cmd_check_invoice)

    a = sub.add_parser("address", help="validate an address and show its kind and receivers")
    a.add_argument("address")
    a.set_defaults(func=_cmd_address)

    c = sub.add_parser(
        "conformance",
        help="run the conformance vectors against a parser adapter",
        description="Example: python -m zip321 conformance -- node adapters/node_adapter.js",
    )
    c.add_argument("command", nargs="*", help="adapter command (default: the built-in Python parser)")
    c.add_argument("--vectors", help="vector file (default: bundled)")
    c.add_argument("--include-placeholders", action="store_true", help="also run vectors with the ZIP's placeholder addresses")
    c.add_argument("--skip-tag", action="append", help="skip vectors with this tag (repeatable)")
    c.add_argument("--only-tag", action="append", help="run only vectors with this tag (repeatable)")
    c.add_argument("--id", action="append", help="run only this vector id (repeatable)")
    c.add_argument("--strict-codes", action="store_true", help="error codes must match exactly")
    c.add_argument("--jobs", "-j", type=int, default=8)
    c.add_argument("--json", action="store_true")
    c.add_argument("--list", action="store_true", help="list the selected vectors and exit")
    c.set_defaults(func=_cmd_conformance)

    d = sub.add_parser("adapter", help="read a URI on stdin, print JSON (the conformance adapter protocol)")
    d.set_defaults(func=_cmd_adapter)

    args = ap.parse_args(argv)
    return args.func(args)
