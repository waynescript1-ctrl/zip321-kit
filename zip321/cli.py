"""Command line: python -m zip321 {make,qr,parse,lint,check-invoice,attacks,guard,mcp,scan,privacy,walletconnect,monitor,frost-check,recovery-check,refund-check,scenarios,address,memo,conformance,adapter}."""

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
from .shielded import require_orchard_issues, shielded_only_issues
from .textsafety import text_safety_issues
from .uri import MEMO_MAX, Payment, build, decode_memo, encode_memo, parse, parse_amount

SHIELDED_HELP = "refuse transparent recipients and Unified Addresses with a transparent receiver (ZIP 316)"
ORCHARD_HELP = "refuse recipients without an Orchard receiver: transparent, TEX, Sapling, and Unified Addresses with no Orchard receiver (ZIP 316)"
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


def _cmd_fuzz(args) -> int:
    from .fuzz import main as fuzz_main

    sys.stdout.reconfigure(encoding="utf-8")
    return fuzz_main(args)


def _fail(exc: Zip321Error) -> int:
    print(f"error: {exc.code}" + (f" in '{exc.param}'" if exc.param else ""), file=sys.stderr)
    print(f"  {exc.explanation}", file=sys.stderr)
    if exc.detail:
        print(f"  detail: {exc.detail}", file=sys.stderr)
    return 1


def _guard_issues(req, args) -> list[tuple[str, object]]:
    """(flag name, issue) for --shielded-only and --require-orchard, in that order."""
    out = []
    if getattr(args, "shielded_only", False):
        out += [("shielded-only", i) for i in shielded_only_issues(req)]
    if getattr(args, "require_orchard", False):
        out += [("require-orchard", i) for i in require_orchard_issues(req)]
    return out


def _guard_refused(req, args) -> bool:
    """Print every recipient refused by --shielded-only / --require-orchard to stderr; True if there is any."""
    issues = _guard_issues(req, args)
    for flag, i in issues:
        print(f"{flag}: {i.code} {i.message}", file=sys.stderr)
    return bool(issues)


def _write_png(uri: str, target: str, ecc: str) -> None:
    path = target or qr_filename(uri, "png")
    Path(path).write_bytes(qr_png(uri, ecc))
    print(f"QR saved to {path}", file=sys.stderr)


def _cmd_qr(args) -> int:
    try:
        req = parse(args.uri, network=args.network, check_addresses=not args.no_address_check)
        if _guard_refused(req, args):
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
        if _guard_refused(parse(uri), args):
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
    try:
        issues = _guard_issues(req, args)
    except Zip321Error as exc:
        return _fail(exc)
    if args.json:
        out = req.to_json()
        for flag, on in (("shielded-only", args.shielded_only), ("require-orchard", args.require_orchard)):
            if on:
                mine = [i for f, i in issues if f == flag]
                out[flag.replace("-", "_")] = {"ok": not mine, "issues": [i.to_json() for i in mine]}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1 if issues else 0
    for flag, i in issues:
        print(f"{flag}: {i.code} {i.message}", file=sys.stderr)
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
    for t in text_safety_issues(req):
        print(f"warning ({t.param}): {t.code} [{t.detail}]", file=sys.stderr)
    if issues:
        for flag, what in (("shielded-only", "not fully shielded"), ("require-orchard", "without an Orchard receiver")):
            n = len({i.payment for f, i in issues if f == flag})
            if n:
                print(f"{flag}: {n} of {len(req.payments)} recipient(s) {what}")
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
        report = check_invoice(args.uri, text, known=args.known)
    except (InvoiceError, OSError) as exc:
        print(f"invoice error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report.to_json(args.lang), ensure_ascii=False, indent=2))
    else:
        print(format_report(report, args.lang))
    return 0 if report.ok else 1


def _cmd_attacks(args) -> int:
    from .attacks import format_table, run

    results = run()
    print(json.dumps([r.to_json() for r in results], indent=2) if args.json else format_table(results))
    return 0 if all(r.passed for r in results) else 1


def _cmd_guard(args) -> int:
    from .guard import Guard, Policy, PolicyError, _deny

    try:
        policy = Policy.load(args.policy)
    except PolicyError as exc:
        verdict, code = _deny("POLICY_ERROR", str(exc)), 2
    else:
        verdict = Guard(policy, args.state).check(args.uri, record=not args.dry_run)
        code = 0 if verdict.allowed else 1
    print(json.dumps(verdict.to_json(), ensure_ascii=False, indent=2) if args.json else verdict.format())
    return code


def _read_arg(value: str) -> str:
    """A value given inline, as @file, or as '-' (stdin)."""
    if value == "-":
        return sys.stdin.read()
    if value.startswith("@"):
        with open(value[1:], encoding="utf-8-sig") as f:
            return f.read()
    return value


def _cmd_mcp(args) -> int:
    from . import mcp
    from .guard import PolicyError

    if not args.policy and not args.ufvk and not args.refund_ufvk and not args.keyscan_root:
        print("give --policy (check_payment_request), --ufvk (check_transaction), --refund-ufvk (check_refund), "
              "--keyscan-root (keyscan)", file=sys.stderr)
        return 2
    try:
        ufvk = _read_arg(args.ufvk).strip() if args.ufvk else None
        refund_ufvk = _read_arg(args.refund_ufvk).strip() if args.refund_ufvk else None
        return mcp.main(args.policy, args.state, ufvk, tuple(args.own_address or ()), refund_ufvk, args.lightwalletd,
                        args.keyscan_root)
    except PolicyError as exc:
        print(f"policy error: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"viewing key error: {exc}", file=sys.stderr)
        return 2


def _cmd_txcheck(args) -> int:
    from .txcheck import check_transaction

    try:
        tx_hex, ufvk = _read_arg(args.tx).strip(), _read_arg(args.ufvk).strip()
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    rep = check_transaction(tx_hex, args.uri, ufvk, spent_zat=args.spent_zat, transparent_in_zat=args.transparent_in_zat,
                            own_addresses=tuple(args.own_address or ()), max_fee_zat=args.max_fee_zat)
    print(json.dumps(rep.to_json(), ensure_ascii=False, indent=2) if args.json else rep.format())
    return 0 if rep.matched else 1


def _cmd_refund_check(args) -> int:
    from .monitor import Endpoint, ProbeError
    from .refund import DEFAULT_LIGHTWALLETD, RefundInputError, check_refund, fetch

    try:
        ufvk = _read_arg(args.ufvk).strip()
        provider = _read_arg(args.provider_ufvk).strip() if args.provider_ufvk else None
        uri = _read_arg(args.request).strip()
        tx_hex = _read_arg(args.tx).strip() if args.tx else None
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    txid = args.txid.lower() if args.txid else None
    if txid is not None and (len(txid) != 64 or any(c not in "0123456789abcdef" for c in txid)):
        print("error: a txid is 64 hex characters", file=sys.stderr)
        return 2
    height = tip = None
    source = "offline (--tx)"
    if tx_hex is None:
        if txid is None:
            print("error: give --txid (looked up on lightwalletd) or --tx (raw hex, offline)", file=sys.stderr)
            return 2
        try:
            from .txcheck import parse_ufvk

            net = parse_ufvk(ufvk).network
        except ValueError as exc:
            print(f"error: the customer's viewing key: {exc}", file=sys.stderr)
            return 2
        try:
            ep = Endpoint.parse(args.lightwalletd) if args.lightwalletd else Endpoint(*DEFAULT_LIGHTWALLETD.get(net, ("", 0)), net)
            tx_hex, height, tip = fetch(txid, ep.host, ep.port, ep.tls, args.timeout)
        except (ProbeError, OSError, ValueError) as exc:
            print(f"error: lightwalletd lookup failed, no verdict: {exc}", file=sys.stderr)
            return 2
        source = f"lightwalletd {ep.name}"
    try:
        rep = check_refund(uri, ufvk, tx_hex=tx_hex, txid=txid, height=height, tip=tip, confirmations=args.confirmations,
                           min_confirmations=args.min_confirmations, provider_ufvk=provider, source=source)
    except RefundInputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(rep.to_json(), ensure_ascii=False, indent=2) if args.json else rep.format())
    return rep.exit_code


def _cmd_scenarios(args) -> int:
    from . import scenarios

    return scenarios.main((["--markdown"] if args.markdown else []) + (["--verbose"] if args.verbose else []))


def _cmd_scan(args) -> int:
    from .scan import exit_code, scan_paths, to_json

    stdin_text = sys.stdin.read() if "-" in args.paths else None
    try:
        found = scan_paths(args.paths, stdin_text, args.seed_words)
    except FileNotFoundError as exc:
        print(f"error: no such file or directory: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(to_json(found))
    else:
        for f in found:
            print(f.format())
        secrets = sum(f.severity != "exposure" for f in found)
        print(f"{secrets} secret(s) or viewing key(s), {len(found) - secrets} exposure(s)")
    return exit_code(found, args.strict)


def _cmd_keyscan(args) -> int:
    import subprocess as _sp

    from .keyscan import ALLOW_FILE, format_github, keyscan, to_sarif

    try:
        hits, allowed = keyscan(args.path, args.history, args.seed_words)
    except FileNotFoundError as exc:
        print(f"error: no such file or directory: {exc}", file=sys.stderr)
        return 2
    except (_sp.CalledProcessError, OSError) as exc:
        print(f"error: git history unreadable ({exc})", file=sys.stderr)
        return 2
    scope = "working tree and git history" if args.history else "working tree"
    summary = f"{len(hits)} finding(s) in the {scope}, {allowed} allowlisted in {ALLOW_FILE}"
    if args.format == "github":
        for line in format_github(hits, args.path_prefix or ""):
            print(line)
        print(summary)
    elif args.format == "sarif":
        print(json.dumps(to_sarif(hits, args.path_prefix or ""), indent=2))
        print(summary, file=sys.stderr)
    else:
        for h in hits:
            print(h.format())
        print(summary)
    return 1 if hits else 0


def _cmd_keyscan_bench(args) -> int:
    from .keyscan_bench import run_bench, write_report

    report = run_bench(seed=args.seed)
    if args.out:
        write_report(report, args.out)
    print(report["text"])
    return 0 if report["keyscan"]["false_positives"] == 0 and report["keyscan"]["missed"] == 0 else 1


def _cmd_privacy(args) -> int:
    from .scan import explain_link

    try:
        lines = explain_link(args.uri, args.lang)
    except Zip321Error as exc:
        return _fail(exc)
    print("\n".join(lines))
    return 0


def _cmd_walletconnect(args) -> int:
    from .walletconnect import TransferError, transfer_request

    try:
        out = transfer_request(args.uri, args.funding_source)
    except TransferError as exc:
        print(f"error: {exc.code}: {exc.detail}", file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def _cmd_monitor(args) -> int:
    import time

    from . import monitor

    try:
        if args.endpoint:
            endpoints = [monitor.Endpoint.parse(s) for s in args.endpoint]
        else:
            endpoints = [monitor.Endpoint(h, p, n) for h, p, n in monitor.DEFAULT_ENDPOINTS
                         if args.network in ("all", n)]
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    code, runs, watch = 0, 0, args.watch is not None
    explorers = {}
    for spec in args.explorer or []:
        net, _, tmpl = spec.partition("=")
        if net not in ("main", "test", "regtest") or "{height}" not in tmpl:
            print(f"error: --explorer {spec!r}: NET=URL with {{height}}", file=sys.stderr)
            return 2
        explorers[net] = tmpl
    try:
        while True:
            if args.consensus and args.txid:
                try:
                    report = monitor.tx_consensus(endpoints, args.txid, args.timeout)
                except ValueError as exc:
                    print(f"error: --txid: {exc}", file=sys.stderr)
                    return 2
                print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else monitor.format_tx_consensus(report))
                return 0 if report["ok"] else 1
            if args.consensus:
                report = monitor.consensus_once(endpoints, args.timeout, args.max_lag, args.depth, explorers)
                code = 0 if report["ok"] else 1
                print(json.dumps(report, ensure_ascii=False, indent=None if watch else 2) if args.json
                      else monitor.format_consensus(report) + ("\n" if watch else ""), flush=True)
                runs += 1
                if args.watch is None or (args.count and runs >= args.count):
                    return code
                time.sleep(args.watch)
                continue
            report = monitor.run_once(endpoints, args.timeout, args.max_lag)
            code = 0 if report["ok"] else 1
            if args.json:
                print(json.dumps(report, ensure_ascii=False) if watch else monitor.to_json(report), flush=True)
            else:
                print(monitor.format_report(report, args.lang) + ("\n" if watch else ""), flush=True)
            runs += 1
            if args.watch is None or (args.count and runs >= args.count):
                return code
            time.sleep(args.watch)
    except KeyboardInterrupt:
        return code


def _endpoint_for(spec: str | None, network: str):
    from . import monitor

    if spec:
        return monitor.Endpoint.parse(spec)
    host, port, net = next(e for e in monitor.DEFAULT_ENDPOINTS if e[2] == network)
    return monitor.Endpoint(host, port, net)


def _cmd_frost_check(args) -> int:
    from . import frost

    try:
        request = Path(args.request_file).read_text(encoding="utf-8").strip() if args.request_file else args.request
        group = frost.load_group(frost.read_json(args.group))
        if args.auth:
            auths = frost.load_authorizations(frost.read_json(args.auth))
        else:
            if not (args.message_file and args.signature):
                raise frost.FormatError("give --auth FILE, or --message-file with --signature (and --randomizer)")
            auths = [frost.raw_authorization(Path(args.message_file).read_bytes(), args.signature, args.randomizer)]
        row, rows = None, None
        if args.payment:
            row = frost.read_json(args.payment)
        elif args.export:
            rows = frost.read_json(args.export).get("rows", [])
        if args.auth_id:
            auths = [a for a in auths if a.auth_id == args.auth_id]
        if not auths:
            raise frost.FormatError("no authorization" + (f" with id {args.auth_id}" if args.auth_id else ""))
        if len(auths) > 1 and rows is None:
            raise frost.FormatError(f"{len(auths)} authorizations in the file: pick one with --auth-id")
        if rows is not None:
            pairs = [(a, frost.find_row(rows, a, args.txid)) for a in auths]
            pairs = [(a, r) for a, r in pairs if r is not None]
            if not pairs:
                raise frost.FormatError("no row of the export names this authorization (FROST:<id>) or --txid")
            auth, row = pairs[0]
        else:
            auth = auths[0]
        endpoint = None
        if args.live:
            text = request or auth.message.decode("utf-8", "replace")
            net = args.network or ("test" if text.startswith(("zcash:utest", "zcash:ztestsapling", "zcash:tm"))
                                   or "network: testnet" in text else "main")
            endpoint = _endpoint_for(args.lightwalletd, net)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if (args.live or args.explorer) and row is None:
        print("error: --live and --explorer check a payment row: give --payment or --export", file=sys.stderr)
        return 2
    rep = frost.run(request, group, auth, row, endpoint, args.explorer, args.timeout)
    if args.json:
        print(json.dumps(rep.to_json(), ensure_ascii=False, indent=2))
    else:
        print(f"zip321 frost-check: authorization FROST:{auth.auth_id} ({auth.source})")
        print(rep.format())
    return 0 if rep.ok else 1


def _cmd_recovery_check(args) -> int:
    from . import monitor, recovery

    res = recovery.Result()
    phrase = None
    if args.phrase_file == "-":
        phrase = sys.stdin.read()
    elif args.phrase_file:
        try:
            phrase = Path(args.phrase_file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    elif args.ask:
        import getpass

        phrase = getpass.getpass("backup words (not shown): ")
    if phrase is not None:
        recovery.check_phrase(phrase, res)
        phrase = None  # noqa: F841 - drop the reference as soon as it is checked
    tip, first_rx = args.tip, None
    if args.live or args.first_txid:
        ep = _endpoint_for(args.lightwalletd, args.network)
        try:
            if args.live and tip is None:
                tip = monitor.get_latest_block(ep.host, ep.port, args.timeout, ep.tls)["height"]
                res.add("INFO", "tip", f"{tip} from {ep.name} (read-only GetLatestBlock)")
            if args.first_txid:
                first_rx = monitor.get_transaction(ep.host, ep.port, args.first_txid, args.timeout, ep.tls)["height"]
                res.add("INFO", "first payment", f"tx {args.first_txid[:16]}… mined at {first_rx} ({ep.name})")
        except (OSError, monitor.ProbeError, ValueError) as exc:
            res.add("WARN", "live", f"{ep.name}: {type(exc).__name__}: {exc}")
    if args.birthday is not None or args.no_birthday:
        recovery.check_birthday(args.birthday, args.network, tip, first_rx, res)
    if not res.checks:
        print("error: nothing to check: give --phrase-file FILE|-, --ask, --birthday N or --no-birthday",
              file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res.to_json(), ensure_ascii=False, indent=2))
    else:
        print("zip321 recovery-check (no word of the phrase is printed)")
        print(res.format())
    return 0 if res.ok else 1


def _cmd_address(args) -> int:
    try:
        info = decode_address(args.address)
    except Zip321Error as exc:
        return _fail(exc)
    print(json.dumps(info.to_json(), indent=2))
    return 0


def memo_kind(memo: bytes) -> str:
    """ZIP 302 reading of a memo's first byte."""
    if not memo or memo[0] <= 0xF4:
        return "text"
    if memo[0] == 0xF6 and not any(memo[1:]):
        return "no-memo"
    if memo[0] in (0xF5, 0xFF):
        return "arbitrary-data"
    return "reserved"


def memo_info(memo: bytes) -> dict:
    try:
        text = memo.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    return {
        "base64url": encode_memo(memo),
        "bytes": len(memo),
        "remaining": MEMO_MAX - len(memo),
        "hex": memo.hex(),
        "text": text,
        "zip302": memo_kind(memo),
    }


def _cmd_memo(args) -> int:
    value = sys.stdin.buffer.read().decode("utf-8").rstrip("\r\n") if args.value == "-" else args.value
    try:
        memo = value.encode("utf-8") if args.mode == "encode" else decode_memo(value)
        out = memo_info(memo)
    except Zip321Error as exc:
        return _fail(exc)
    print(json.dumps(out, indent=2, ensure_ascii=False))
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
    m.add_argument("--require-orchard", action="store_true", help=ORCHARD_HELP)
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
    q.add_argument("--require-orchard", action="store_true", help=ORCHARD_HELP)
    q.set_defaults(func=_cmd_qr)

    p = sub.add_parser("parse", help="validate and explain a payment URI")
    p.add_argument("uri")
    p.add_argument("--network", choices=["main", "test", "regtest"])
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-address-check", action="store_true", help="check URI syntax only")
    p.add_argument("--shielded-only", action="store_true", help=SHIELDED_HELP + "; exit 1 if any")
    p.add_argument("--require-orchard", action="store_true", help=ORCHARD_HELP + "; exit 1 if any")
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
    ci.add_argument("--known", action="append", default=[], metavar="ADDRESS",
                    help="an address you trust (address book); a link address that imitates it is flagged; repeatable")
    ci.add_argument("--lang", choices=list(LANGS), default="en")
    ci.add_argument("--json", action="store_true")
    ci.set_defaults(func=_cmd_check_invoice)

    at = sub.add_parser(
        "attacks",
        help="run named payment-request tricks and honest requests through the checks; print CAUGHT/MISSED",
        description="Exit codes: 0 every trick is caught and no honest request is flagged, 1 otherwise.",
    )
    at.add_argument("--json", action="store_true")
    at.set_defaults(func=_cmd_attacks)

    gd = sub.add_parser(
        "guard",
        help="ALLOW or DENY a payment URI under an owner's policy (for agents and automated payers)",
        description="Exit codes: 0 ALLOW, 1 DENY, 2 the policy is unusable (also DENY). See docs/GUARD.md.",
    )
    gd.add_argument("uri")
    gd.add_argument("--policy", required=True, help="policy JSON (see docs/GUARD.md)")
    gd.add_argument("--state", help="state file for daily limits and replay (default: the policy's state_file, else memory)")
    gd.add_argument("--dry-run", action="store_true", help="do not record an allowed payment")
    gd.add_argument("--json", action="store_true")
    gd.set_defaults(func=_cmd_guard)

    mc = sub.add_parser("mcp", help="run the guard as an MCP server on stdio (tools: check_payment_request, check_transaction, check_refund, keyscan)")
    mc.add_argument("--policy", help="policy JSON, fixed for the whole session (enables check_payment_request)")
    mc.add_argument("--state", help="state file (default: the policy's state_file, else memory)")
    mc.add_argument("--ufvk", help="the payer's Unified Full Viewing Key, inline or @file (enables check_transaction)")
    mc.add_argument("--own-address", action="append", help="an address of the payer: outputs to it count as change (repeatable)")
    mc.add_argument("--refund-ufvk", help="the refund receiver's UFVK, inline or @file (enables check_refund)")
    mc.add_argument("--lightwalletd", metavar="HOST[:PORT[:NET]]", help="server check_refund reads a txid from (default: zec.rocks / testnet.zec.rocks)")
    mc.add_argument("--keyscan-root", metavar="DIR", help="project directory the keyscan tool may read (enables keyscan; paths outside are refused)")
    mc.set_defaults(func=_cmd_mcp)

    tc = sub.add_parser(
        "txcheck",
        help="check a built transaction against the payment request before broadcasting it (MATCH / MISMATCH)",
        description="Opens the outputs of a raw v5/v6 transaction with the payer's viewing keys (IVK, OVK), recomputes note commitments and compares them "
                    "with the request: recipients, amounts, memos, extra outputs, network, ZIP 317 fee. "
                    "Exit codes: 0 MATCH, 1 MISMATCH (also anything unreadable), 2 a file cannot be read. See docs/TXCHECK.md.",
    )
    tc.add_argument("--tx", required=True, help="raw transaction hex, inline, @file or - (stdin)")
    tc.add_argument("--uri", required=True, help="the zcash: payment request the transaction should pay")
    tc.add_argument("--ufvk", required=True, help="the payer's Unified Full Viewing Key, inline or @file")
    tc.add_argument("--spent-zat", type=int, help="total value of the shielded notes spent (proves unreadable outputs carry 0)")
    tc.add_argument("--transparent-in-zat", type=int, help="total value of the transparent inputs, if any")
    tc.add_argument("--own-address", action="append", help="an address of the payer: outputs to it count as change (repeatable)")
    tc.add_argument("--max-fee-zat", type=int, help="accept a fee up to this (default: the ZIP 317 conventional fee)")
    tc.add_argument("--json", action="store_true")
    tc.set_defaults(func=_cmd_txcheck)

    rf = sub.add_parser(
        "refund-check",
        help="did a refund arrive? the refund transaction against the refund request, with the receiver's viewing key",
        description="Verdicts: REFUNDED (exit 0), SHORT / WRONG_ADDRESS / NOT_FOUND (exit 1), PENDING (exit 3: fewer "
                    "confirmations than required), bad input (exit 2). The transaction is looked up on lightwalletd by txid "
                    "(read-only, only the txid is sent) or given as raw hex. See docs/REFUND.md.",
    )
    rf.add_argument("--request", required=True, help="the refund request: a zcash: link with the refund address, amount, memo (inline or @file)")
    rf.add_argument("--txid", help="the refund txid the provider gave")
    rf.add_argument("--ufvk", required=True, help="the refund receiver's Unified Full Viewing Key, inline or @file")
    rf.add_argument("--provider-ufvk", help="the provider's UFVK (optional): its outgoing key shows where a shielded refund went")
    rf.add_argument("--tx", help="raw transaction hex instead of a lookup (inline, @file or -)")
    rf.add_argument("--confirmations", type=int, help="with --tx: its confirmation count (default 0 = unconfirmed)")
    rf.add_argument("--min-confirmations", type=int, default=3, help="confirmations before REFUNDED/SHORT is final (default 3)")
    rf.add_argument("--lightwalletd", metavar="HOST[:PORT[:NET]]", help="server for the lookup (default: zec.rocks / testnet.zec.rocks)")
    rf.add_argument("--timeout", type=float, default=15.0)
    rf.add_argument("--json", action="store_true")
    rf.set_defaults(func=_cmd_refund_check)

    sn = sub.add_parser("scenarios", help="run the tricky-question scenarios (docs/SCENARIOS.md) and print N/N PASS")
    sn.add_argument("--markdown", action="store_true", help="print docs/SCENARIOS.md instead")
    sn.add_argument("--verbose", action="store_true", help="show the output of every command")
    sn.set_defaults(func=_cmd_scenarios)

    sc = sub.add_parser(
        "scan",
        help="find seed phrases, spending and viewing keys, payment links and addresses in files or stdin",
        description="Exit codes: 0 nothing secret (exposures are listed), 1 a secret or viewing key "
                    "(or, with --strict, anything), 2 a path does not exist. Secrets are never printed in full.",
    )
    sc.add_argument("paths", nargs="+", help="files, directories (recursive) or - for stdin")
    sc.add_argument("--seed-words", type=int, default=12, help="BIP 39 words in a row that count as a seed phrase (default 12)")
    sc.add_argument("--strict", action="store_true", help="exit 1 on any finding, also payment links and addresses")
    sc.add_argument("--json", action="store_true")
    sc.set_defaults(func=_cmd_scan)

    ks = sub.add_parser(
        "keyscan",
        help="pre-commit/CI gate: find seed phrases, spending and viewing keys and wallet files, also in git history",
        description="Exit codes: 0 clean, 1 any finding not in .zip321-keyscan-allow, 2 path or git history unreadable. "
                    "Keys are never printed: file, line, commit, kind and a fingerprint (first 6 characters:sha256[:12]).",
    )
    ks.add_argument("path", nargs="?", default=".", help="directory or file (default .)")
    ks.add_argument("--history", action="store_true", help="also scan every blob reachable in git history")
    ks.add_argument("--seed-words", type=int, default=12, help="BIP 39 words in a row that count as a seed phrase (default 12)")
    ks.add_argument("--format", choices=("text", "github", "sarif"), default="text",
                    help="text (default); github: ::error annotations on the PR lines; sarif: SARIF 2.1.0 on stdout")
    ks.add_argument("--path-prefix", help="with --format github/sarif: prepend this to paths (PATH relative to the repository root)")
    ks.set_defaults(func=_cmd_keyscan)

    kb = sub.add_parser(
        "keyscan-bench",
        help="generate leak and look-alike cases from a fixed seed and report keyscan's recall and false positives",
        description="Exit codes: 0 every leak found and no false positive, 1 otherwise. "
                    "Uses gitleaks/trufflehog on the same cases only if already installed (nothing is downloaded).",
    )
    kb.add_argument("--seed", type=int, default=20261220, help="random seed for the generated cases (default 20261220)")
    kb.add_argument("--out", metavar="PREFIX", help="also write PREFIX.json and PREFIX.txt")
    kb.set_defaults(func=_cmd_keyscan_bench)

    pv = sub.add_parser("privacy", help="what a payment link reveals, to whoever sees it and on chain")
    pv.add_argument("uri")
    pv.add_argument("--lang", choices=list(LANGS), default="en", help="language of the explanation")
    pv.set_defaults(func=_cmd_privacy)

    wc = sub.add_parser(
        "walletconnect",
        help="turn a payment link into a WalletConnect zcash_transfer request (Zcash Wallet Adapter), strictly checked",
    )
    wc.add_argument("uri")
    wc.add_argument("--funding-source", choices=["shielded", "transparent"], default="shielded")
    wc.set_defaults(func=_cmd_walletconnect)

    mo = sub.add_parser(
        "monitor",
        help="check public lightwalletd servers: reachable, right chain, height, latency, lag behind the others",
        description="Read-only (GetLightdInfo, no keys). Exit codes: 0 every endpoint healthy, 1 an endpoint is "
                    "down, on the wrong chain or more than --max-lag blocks behind the highest on its network, "
                    "2 a bad --endpoint. See docs/MONITOR.md.",
    )
    mo.add_argument("--endpoint", action="append", metavar="HOST[:PORT[:NET]]",
                    help="check this server instead of the defaults (repeatable; NET main|test; prefix plain:// for no TLS)")
    mo.add_argument("--network", choices=["main", "test", "all"], default="all", help="which default servers to check")
    mo.add_argument("--max-lag", type=int, default=3, help="blocks an endpoint may trail the highest one (default 3)")
    mo.add_argument("--timeout", type=float, default=10.0, help="seconds per endpoint (default 10)")
    mo.add_argument("--watch", type=float, metavar="SECONDS", help="repeat every SECONDS until Ctrl+C (JSON: one line per run)")
    mo.add_argument("--count", type=int, default=0, help="with --watch: stop after this many runs (0 = no limit)")
    mo.add_argument("--lang", choices=list(LANGS), default="en", help="language of the table (JSON stays English)")
    mo.add_argument("--json", action="store_true")
    mo.add_argument("--consensus", action="store_true",
                    help="compare the block hash at one common height across servers and operators; exit 1 on a "
                         "different hash (fork or stale branch), a stalled server, or a single operator")
    mo.add_argument("--depth", type=int, default=2, help="with --consensus: compare this many blocks below the "
                    "lowest tip within --max-lag (default 2)")
    mo.add_argument("--txid", help="with --consensus: compare one transaction (GetTransaction) across the servers instead "
                    "of a block: same bytes, same height (use --network main or test)")
    mo.add_argument("--explorer", action="append", metavar="NET=URL",
                    help="with --consensus: a block explorer as one more source, URL with {height} returning JSON "
                         "with 'hash', e.g. test=https://api.testnet.cipherscan.app/api/block/{height}")
    mo.set_defaults(func=_cmd_monitor)

    fc = sub.add_parser(
        "frost-check",
        help="check a FROST (RedPallas, t of n) authorization against a ZIP 321 request, and the paid row",
        description="Signature under the group key (re-randomized FROST), what was signed vs the request "
                    "(address, amount, memo), the payment row vs the request, and with --live the txid in its "
                    "block on lightwalletd. Exit 0 no failure, 1 a check failed, 2 bad input. See docs/FROST.md.",
    )
    fc.add_argument("--request", help="the ZIP 321 URI (default: the signed message, if it is one)")
    fc.add_argument("--request-file", help="file holding the ZIP 321 URI")
    fc.add_argument("--group", required=True, help="group public key: ashyq-frost-group/1, a fund file with 'frost', "
                    "or a frost-core PublicKeyPackage JSON")
    fc.add_argument("--auth", help="ashyq-frost-auth/1 JSON, or a fund file listing authorizations")
    fc.add_argument("--auth-id", help="pick the authorization FROST:<id> (16 hex) from a file with several")
    fc.add_argument("--message-file", help="raw signed message (instead of --auth)")
    fc.add_argument("--signature", help="64-byte signature, hex (with --message-file)")
    fc.add_argument("--randomizer", help="32-byte randomizer, hex (re-randomized FROST; with --message-file)")
    fc.add_argument("--payment", help="JSON row: txid, block_height, amount_zat, memo_raw, direction, address (optional)")
    fc.add_argument("--export", help="a viewing-key export with 'rows'; the row is found by --txid or by FROST:<id> in its memo")
    fc.add_argument("--txid", help="with --export: the row of this txid")
    fc.add_argument("--live", action="store_true", help="look the txid up on lightwalletd (read-only)")
    fc.add_argument("--lightwalletd", metavar="HOST[:PORT[:NET]]", help="server for --live (default: the first default "
                    "server of the request's network)")
    fc.add_argument("--network", choices=["main", "test"], help="network for --live (default: from the request)")
    fc.add_argument("--explorer", metavar="URL", help="explorer URL with {txid} returning JSON with blockHash/blockHeight, "
                    "e.g. https://api.testnet.cipherscan.app/api/tx/{txid}")
    fc.add_argument("--timeout", type=float, default=15.0)
    fc.add_argument("--json", action="store_true")
    fc.set_defaults(func=_cmd_frost_check)

    rc = sub.add_parser(
        "recovery-check",
        help="check a wallet backup without showing it: BIP 39 words, checksum, length, birthday height",
        description="The phrase is read from a file, stdin (-) or a hidden prompt (--ask), never from the command "
                    "line, and no word of it is printed. Exit 0 well formed, 1 a check failed, 2 bad input. "
                    "See docs/RECOVERY.md.",
    )
    rc.add_argument("--phrase-file", metavar="FILE|-", help="file with the words, or - for stdin")
    rc.add_argument("--ask", action="store_true", help="type the words at a hidden prompt")
    rc.add_argument("--birthday", type=int, help="the birthday height written with the backup")
    rc.add_argument("--no-birthday", action="store_true", help="the backup has no birthday height (say what that costs)")
    rc.add_argument("--network", choices=["main", "test"], default="main")
    rc.add_argument("--tip", type=int, help="current chain height (instead of --live)")
    rc.add_argument("--live", action="store_true", help="ask a lightwalletd server for the tip (read-only)")
    rc.add_argument("--first-txid", help="txid of the wallet's first incoming payment: the birthday must not be after it "
                    "(height looked up on lightwalletd, read-only)")
    rc.add_argument("--lightwalletd", metavar="HOST[:PORT[:NET]]", help="server for --live / --first-txid")
    rc.add_argument("--timeout", type=float, default=15.0)
    rc.add_argument("--json", action="store_true")
    rc.set_defaults(func=_cmd_recovery_check)

    a = sub.add_parser("address", help="validate an address and show its kind and receivers")
    a.add_argument("address")
    a.set_defaults(func=_cmd_address)

    m = sub.add_parser(
        "memo",
        help="encode UTF-8 text as a ZIP 321 memo, or decode one; shows bytes left of 512 and the ZIP 302 kind",
    )
    m.add_argument("mode", choices=["encode", "decode"])
    m.add_argument("value", help="text to encode, or unpadded base64url to decode; '-' reads stdin")
    m.set_defaults(func=_cmd_memo)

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

    fz = sub.add_parser(
        "fuzz",
        help="differential fuzz: generated ZIP 321 links through every local parser; exit 1 if this kit is at fault",
        description="Generates valid and invalid links (seeded), runs them through this package, web/zip321.js and "
                    "the JavaScript parsers installed under tools/conformance/js, and reports every disagreement.",
    )
    fz.add_argument("--n", type=int, default=10_000, help="number of cases (default 10000)")
    fz.add_argument("--seed", type=int, default=321)
    fz.add_argument("--json", metavar="FILE", help="write the full report (e.g. docs/runs/fuzz-<date>.json)")
    fz.add_argument("--node", help="node executable (default: from PATH)")
    fz.add_argument("--js-dir", help="directory with node_modules of the other JavaScript parsers "
                                     "(default: tools/conformance/js or $ZIP321_JS_PARSERS)")
    fz.set_defaults(func=_cmd_fuzz)

    args = ap.parse_args(argv)
    return args.func(args)
