/*
 * invoice.js - compare a ZIP 321 payment link with a trusted invoice.
 * A port of zip321/invoice.py: same finding codes, same order, same values;
 * tests/test_web_js.py runs both on zip321/vectors/invoice-vectors.json.
 *
 * Addresses are equal only when their decoded bytes are equal (the upper-case
 * QR form of a Bech32 address equals the lower-case one). A Unified Address is
 * NOT equal to one of its receivers or to another Unified Address sharing a
 * receiver: anyone can wrap a merchant's receiver together with their own
 * Orchard receiver, and a wallet pays the receiver it prefers.
 * MIT License.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./zip321.js"));
  else root.Zip321Invoice = factory(root.Zip321);
})(typeof self !== "undefined" ? self : this, function (Z) {
  "use strict";
  const I = Z._internal;
  const NETWORKS = ["main", "test", "regtest"];
  const NETWORK_NAMES = { main: "mainnet", test: "testnet", regtest: "regtest" };
  const OK_CODES = ["ALL_MATCH", "MATCH"];
  const NOTE_CODES = ["SHARES_RECEIVER", "AMOUNT_DECIMAL_SHIFT"];
  const MONEY_CODES = ["ADDRESS_DIFFERS", "AMOUNT_DIFFERS", "AMOUNT_MISSING", "ASSET_INSTEAD", "MISSING_RECIPIENT", "EXTRA_RECIPIENT", "NETWORK_DIFFERS"];
  const TC_NAMES = { 0: "p2pkh", 1: "p2sh", 2: "sapling", 3: "orchard" };
  const NONE = "—";

  class InvoiceError extends Error {}

  // ------------------------------------------------------------ addresses
  function addressIdentity(addr) {
    if (addr.includes("1")) {
      try { const [hrp, payload] = I.bech32Decode(addr); return "bech32:" + hrp + ":" + I.hex(payload); } catch (e) { /* not Bech32 */ }
    }
    return "base58:" + I.hex(I.base58checkDecode(addr));
  }

  function readCompact(buf, pos) {
    const first = buf[pos];
    if (first < 0xfd) return [first, pos + 1];
    const size = first === 0xfd ? 2 : first === 0xfe ? 4 : 8;
    let v = 0;
    for (let i = size - 1; i >= 0; i--) v = v * 256 + buf[pos + 1 + i];
    return [v, pos + 1 + size];
  }

  function addressReceivers(addr) {
    const info = Z.decodeAddress(addr);
    if (info.kind === "p2pkh" || info.kind === "p2sh") return { [info.kind]: I.hex(I.base58checkDecode(addr).subarray(2)) };
    const payload = I.bech32Decode(addr)[1];
    if (info.kind === "sapling") return { sapling: I.hex(payload) };
    if (info.kind === "tex") return { p2pkh: I.hex(payload) };
    const raw = I.f4jumbleInv(payload);
    const body = raw.subarray(0, raw.length - 16);
    const out = {};
    let pos = 0;
    while (pos < body.length) {
      let tc, ln;
      [tc, pos] = readCompact(body, pos);
      [ln, pos] = readCompact(body, pos);
      if (TC_NAMES[tc] !== undefined) out[TC_NAMES[tc]] = I.hex(body.subarray(pos, pos + ln));
      pos += ln;
    }
    return out;
  }

  function sharedReceivers(a, b) {
    const ra = addressReceivers(a), rb = addressReceivers(b);
    return ["p2pkh", "p2sh", "sapling", "orchard"].filter((n) => ra[n] !== undefined && ra[n] === rb[n]);
  }

  // ------------------------------------------------------------ invoice
  function memoText(m) {
    if (m === null) return NONE;
    try { return JSON.stringify(new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(m)); } catch (e) { return "0x" + I.hex(m); }
  }

  function loadInvoice(data) {
    if (typeof data === "string") {
      try { data = JSON.parse(data.replace(/^\uFEFF/, "")); } catch (e) { throw new InvoiceError("the invoice is not valid JSON: " + e.message); }
    }
    if (Array.isArray(data)) data = { payments: data };
    if (!data || typeof data !== "object" || !Array.isArray(data.payments) || !data.payments.length) {
      throw new InvoiceError('the invoice must be an object with a non-empty "payments" list');
    }
    const topNet = data.network === undefined ? null : data.network;
    if (topNet !== null && !NETWORKS.includes(topNet)) throw new InvoiceError('"network" must be one of ' + NETWORKS.join(", "));
    const allowed = ["address", "amount", "memo", "memo_hex", "label", "network"];
    const lines = data.payments.map((p, k) => {
      const where = "payment " + (k + 1);
      if (!p || typeof p !== "object" || typeof p.address !== "string") throw new InvoiceError(where + ': needs an "address" string');
      const unknown = Object.keys(p).filter((x) => !allowed.includes(x)).sort();
      if (unknown.length) throw new InvoiceError(where + ": unknown field(s) " + unknown.join(", "));
      let info;
      try { info = Z.decodeAddress(p.address); } catch (e) { if (e instanceof Z.Zip321Error) throw new InvoiceError(where + ": " + e.code); throw e; }
      const net = p.network === undefined ? topNet : p.network;
      if (net !== null && !NETWORKS.includes(net)) throw new InvoiceError(where + ': "network" must be one of ' + NETWORKS.join(", "));
      if (net !== null && net !== info.network) throw new InvoiceError(where + ": the address is for " + info.network + ", the invoice says " + net);
      let amount = null;
      if (p.amount !== undefined && p.amount !== null) {
        if (typeof p.amount !== "string") throw new InvoiceError(where + ': write the amount as a string, e.g. "0.1" (JSON numbers are not exact)');
        try { amount = Z.parseAmount(p.amount); } catch (e) { if (e instanceof Z.Zip321Error) throw new InvoiceError(where + ": amount " + JSON.stringify(p.amount) + ": " + e.code); throw e; }
      }
      if (p.memo !== undefined && p.memo_hex !== undefined) throw new InvoiceError(where + ': give "memo" or "memo_hex", not both');
      let memo = null;
      if (p.memo !== undefined) {
        if (typeof p.memo !== "string") throw new InvoiceError(where + ': "memo" must be text');
        memo = new TextEncoder().encode(p.memo);
      } else if (p.memo_hex !== undefined) {
        if (typeof p.memo_hex !== "string" || !/^([0-9a-fA-F]{2})*$/.test(p.memo_hex)) throw new InvoiceError(where + ': "memo_hex" is not hex');
        memo = I.fromHex(p.memo_hex.toLowerCase());
      }
      if (memo !== null && memo.length > 512) throw new InvoiceError(where + ": the memo is longer than 512 bytes");
      const label = p.label === undefined ? null : p.label;
      if (label !== null && typeof label !== "string") throw new InvoiceError(where + ': "label" must be text');
      return { line: k + 1, address: p.address, amountZat: amount, memo, memoGiven: p.memo !== undefined || p.memo_hex !== undefined, label, network: info.network, identity: addressIdentity(p.address) };
    });
    if (new Set(lines.map((l) => l.network)).size > 1) throw new InvoiceError("the invoice mixes networks; one payment request cannot pay both");
    return lines;
  }

  // ------------------------------------------------------------ comparison
  // [factor, "more"|"less"] when `got` is `expected` with the decimal point moved (0.012 for 0.0012), else null
  function decimalShift(expected, got) {
    if (expected <= 0n || got <= 0n || expected === got) return null;
    const big = expected > got ? expected : got, small = expected > got ? got : expected;
    if (big % small !== 0n) return null;
    let q = big / small;
    const factor = q;
    while (q % 10n === 0n) q /= 10n;
    if (q !== 1n) return null;
    return [factor, got > expected ? "more" : "less"];
  }
  const amt = (z) => (z === null ? NONE : Z.formatAmount(z));
  const eqBytes = (a, b) => (a === null || b === null ? a === b : a.length === b.length && a.every((x, i) => x === b[i]));
  function F(code, line, payment, values) { return { code, ok: OK_CODES.includes(code), line: line === undefined ? null : line, payment: payment === undefined ? null : payment, values: values || {} }; }

  function checkInvoice(uri, invoice) {
    const lines = loadInvoice(invoice);
    const network = lines[0].network;
    let req;
    try { req = Z.parse(uri, { network: null }); } catch (e) {
      if (!(e instanceof Z.Zip321Error)) throw e;
      const values = { error: e.code };
      if (e.param) values.param = e.param;
      return { ok: false, findings: [F("LINK_INVALID", null, null, values)], rows: [], warnings: [] };
    }
    const pays = req.payments;
    const ids = pays.map((p) => addressIdentity(p.address));
    const findings = [];
    pays.forEach((p, k) => { if (p.info.network !== network) findings.push(F("NETWORK_DIFFERS", null, k + 1, { addr: p.address, exp: network, got: p.info.network })); });

    const pair = new Map(), used = new Set();
    const take = (pred) => {
      lines.forEach((ln, li) => {
        if (pair.has(li)) return;
        for (let pi = 0; pi < pays.length; pi++) {
          if (!used.has(pi) && pred(ln, pi, pays[pi])) { pair.set(li, pi); used.add(pi); break; }
        }
      });
    };
    take((ln, pi, p) => ids[pi] === ln.identity && p.amountZat === ln.amountZat);
    take((ln, pi) => ids[pi] === ln.identity);
    take((ln, pi, p) => sharedReceivers(ln.address, p.address).length > 0);
    take((ln, pi, p) => ln.amountZat !== null && p.amountZat === ln.amountZat);

    const rows = [];
    lines.forEach((ln, li) => {
      if (!pair.has(li)) {
        findings.push(F("MISSING_RECIPIENT", ln.line, null, { addr: ln.address, exp: amt(ln.amountZat) }));
        rows.push({ line: ln.line, payment: null, expected_address: ln.address, expected_amount: amt(ln.amountZat), actual_address: null, actual_amount: null, status: "missing" });
        return;
      }
      const pi = pair.get(li), p = pays[pi], pos = pi + 1, before = findings.length;
      if (ids[pi] !== ln.identity) {
        findings.push(F("ADDRESS_DIFFERS", ln.line, pos, { exp_addr: ln.address, got_addr: p.address }));
        const shared = sharedReceivers(ln.address, p.address);
        if (shared.length) findings.push(F("SHARES_RECEIVER", ln.line, pos, { recv: shared.join(", ") }));
      }
      if (ln.amountZat !== null && p.amountZat !== ln.amountZat) {
        const v = { addr: ln.address, exp: amt(ln.amountZat) };
        if (p.asset !== null) findings.push(F("ASSET_INSTEAD", ln.line, pos, v));
        else if (p.amountZat === null) findings.push(F("AMOUNT_MISSING", ln.line, pos, v));
        else {
          findings.push(F("AMOUNT_DIFFERS", ln.line, pos, Object.assign({}, v, { got: amt(p.amountZat) })));
          const shift = decimalShift(ln.amountZat, p.amountZat);
          if (shift) findings.push(F("AMOUNT_DECIMAL_SHIFT", ln.line, pos, { exp: v.exp, got: amt(p.amountZat), factor: shift[0].toString(), dir: shift[1] }));
        }
      }
      if (ln.memoGiven && !eqBytes(p.memo, ln.memo)) findings.push(F("MEMO_DIFFERS", ln.line, pos, { addr: ln.address, exp: memoText(ln.memo), got: memoText(p.memo) }));
      if (ln.label !== null && p.label !== ln.label) findings.push(F("LABEL_DIFFERS", ln.line, pos, { exp: JSON.stringify(ln.label), got: p.label === null ? NONE : JSON.stringify(p.label) }));
      const same = findings.length === before;
      if (same) findings.push(F("MATCH", ln.line, pos, { addr: ln.address, exp: amt(ln.amountZat) }));
      rows.push({ line: ln.line, payment: pos, expected_address: ln.address, expected_amount: amt(ln.amountZat), actual_address: p.address, actual_amount: amt(p.amountZat), status: same ? "match" : "differs" });
    });
    pays.forEach((p, pi) => {
      if (used.has(pi)) return;
      findings.push(F("EXTRA_RECIPIENT", null, pi + 1, { addr: p.address, got: amt(p.amountZat) }));
      rows.push({ line: null, payment: pi + 1, expected_address: null, expected_amount: null, actual_address: p.address, actual_amount: amt(p.amountZat), status: "extra" });
    });

    const differs = findings.some((f) => !f.ok);
    const money = findings.some((f) => MONEY_CODES.includes(f.code));
    if (lines.every((l) => l.amountZat !== null) && pays.every((p) => p.amountZat !== null)) {
      const expTotal = lines.reduce((s, l) => s + l.amountZat, 0n);
      const gotTotal = pays.reduce((s, p) => s + p.amountZat, 0n);
      if (expTotal !== gotTotal) findings.push(F("TOTAL_DIFFERS", null, null, { exp: amt(expTotal), got: amt(gotTotal) }));
      else if (money) findings.push(F("SAME_TOTAL_DIFFERENT_SPLIT", null, null, { total: amt(expTotal) }));
      else if (!differs) findings.unshift(F("ALL_MATCH", null, null, { n: String(lines.length), total: amt(expTotal) }));
    } else if (!differs) findings.unshift(F("ALL_MATCH", null, null, { n: String(lines.length), total: NONE }));
    // text safety warnings (zip321/textsafety.py): shown next to the result, they do not change ok
    return { ok: findings.every((f) => f.ok), findings, rows, warnings: Z.textSafetyIssues(req) };
  }

  // ------------------------------------------------------------ messages
  const short = (a) => (a.length <= 22 ? a : a.slice(0, 12) + "…" + a.slice(-6));
  /** Fill a message template. `messages` is Zip321I18N.INVOICE, `errors` is Zip321I18N.ERRORS. */
  function render(f, lang, messages, errors) {
    const tr = f.code === "AMOUNT_DECIMAL_SHIFT" && f.values.dir === "less" ? messages[f.code + "_LESS"] : messages[f.code];
    let text = tr[lang] || tr.en;
    const vals = Object.assign({}, f.values);
    if (f.line !== null) vals.line = String(f.line);
    for (const k of ["addr", "exp_addr", "got_addr"]) if (vals[k] !== undefined) vals[k] = short(vals[k]);
    if (f.code === "LINK_INVALID") { const e = errors[vals.error] || {}; vals.reason = e[lang] || e.en || vals.error; }
    if (f.code === "NETWORK_DIFFERS") { vals.exp = NETWORK_NAMES[vals.exp]; vals.got = NETWORK_NAMES[vals.got]; }
    for (const [k, v] of Object.entries(vals)) text = text.split("{" + k + "}").join(v);
    return text;
  }

  return { checkInvoice, loadInvoice, render, decimalShift, addressIdentity, sharedReceivers, InvoiceError, NOTE_CODES };
});
