/*
 * popup.js - the toolbar popup and the "Check ZIP 321 link" window.
 * Paste a link (or text containing one) to see every field decoded, the
 * findings and a QR code of that exact link; add an invoice to compare
 * the two (a misplaced decimal point is called out). No network access.
 */
(() => {
  "use strict";
  const Z = window.Zip321, E = window.Zip321Ext, INV = window.Zip321Invoice, I18N = window.Zip321I18N;
  const $ = (s) => document.querySelector(s);
  const EVERY_PAGE = { origins: ["<all_urls>"] };
  const params = new URLSearchParams(location.search);
  let lang = "en", network = "main";

  function el(tag, props, children) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k === "text") n.textContent = v; else n.setAttribute(k, v);
    }
    for (const c of [].concat(children || [])) if (c) n.append(c);
    return n;
  }
  const t = (key, values) => E.ui(key, lang, values);

  function applyLang() {
    document.documentElement.lang = lang;
    for (const n of document.querySelectorAll("[data-t]")) n.textContent = t(n.getAttribute("data-t"));
  }

  function memoText(m) {
    if (m === null) return null;
    try { return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(m); } catch (e) { return t("memoBinary", { n: String(m.length) }); }
  }

  function fields(req) {
    return req.payments.map((p, i) => {
      const rows = [[t("address"), p.address, "mono"]];
      if (p.amountZat !== null) rows.push([t("amount"), Z.formatAmount(p.amountZat) + " ZEC"]);
      if (p.memo !== null) rows.push([t("memo"), memoText(p.memo)]);
      if (p.label !== null) rows.push([t("label"), p.label]);
      if (p.message !== null) rows.push([t("message"), p.message]);
      const body = rows.map(([k, v, cls]) => el("tr", {}, [el("th", { text: k }), el("td", cls ? { class: cls, text: v } : { text: v })]));
      return el("div", { class: "payment" }, [
        req.payments.length > 1 ? el("h2", { text: t("payment") + " " + (i + 1) }) : null,
        el("table", { class: "fields" }, el("tbody", {}, body)),
      ]);
    });
  }

  function findingsList(result) {
    const shown = result.findings;
    if (!shown.length) return el("p", { class: "muted", text: t("noFindings") });
    return el("ul", { class: "findings", id: "findings" }, shown.map((f) => el("li", { class: f.level, "data-code": f.code }, [
      (f.param ? "[" + f.param + "] " : "") + E.message(f, lang) + (f.detail ? " (" + f.detail + ")" : "") + (f.afterFix ? " — " + t("afterFix") : ""),
    ])));
  }

  function qr(uri) {
    let code;
    try { code = qrcodegen.QrCode.encodeText(uri, qrcodegen.QrCode.Ecc.MEDIUM); } catch (e) { return el("p", { class: "muted", text: t("qrTooLong") }); }
    const border = 4, dim = code.size + 2 * border, NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${dim} ${dim}`);
    svg.setAttribute("shape-rendering", "crispEdges");
    svg.setAttribute("data-modules", String(code.size));
    const bg = document.createElementNS(NS, "rect");
    bg.setAttribute("width", "100%"); bg.setAttribute("height", "100%"); bg.setAttribute("fill", "#fff");
    const d = [];
    for (let y = 0; y < code.size; y++) for (let x = 0; x < code.size; x++) if (code.getModule(x, y)) d.push(`M${x + border},${y + border}h1v1h-1z`);
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", d.join("")); path.setAttribute("fill", "#000");
    svg.append(bg, path);
    return svg;
  }

  function invoiceBlock(uri, json) {
    let report;
    try { report = INV.checkInvoice(uri, json); } catch (e) {
      if (!(e instanceof INV.InvoiceError)) throw e;
      return el("div", { id: "inv-out" }, [el("h2", { text: t("invoice") }), el("div", { class: "verdict bad", text: "✕ " + t("invoiceBad") }), el("p", { class: "small", text: e.message })]);
    }
    const items = report.findings.map((f) => el("li", {
      class: f.ok ? "ok" : INV.NOTE_CODES.includes(f.code) ? "warn" : "bad", "data-code": f.code,
      text: INV.render(f, lang, I18N.INVOICE, I18N.ERRORS),
    }));
    return el("div", { id: "inv-out" }, [
      el("h2", { text: t("invoice") }),
      el("div", { class: "verdict " + (report.ok ? "ok" : "bad"), text: (report.ok ? "✓ " : "✕ ") + t(report.ok ? "invMatch" : "invNoMatch") }),
      el("ul", { class: "findings" }, items),
    ]);
  }

  function check() {
    const out = $("#out");
    const raw = $("#link").value;
    const m = /zcash:[^\s"'<>]+/i.exec(raw);
    const uri = m ? m[0] : raw.trim();
    if (!uri) { out.replaceChildren(el("p", { class: "muted", text: t("empty") })); return; }
    const result = E.assess(uri, { network: network === "any" ? null : network });
    const blocks = [
      el("div", { class: "verdict " + result.status, id: "verdict", "data-status": result.status, text: { ok: "✓ OK", warn: "! WARN", bad: "✕ BAD" }[result.status] + " — " + t(result.status) }),
    ];
    if (result.report.request) blocks.push(...fields(result.report.request));
    blocks.push(el("h2", { text: t("findings") }), findingsList(result));
    const json = $("#invoice").value.trim();
    if (json) blocks.push(invoiceBlock(uri, json));
    blocks.push(el("h2", { text: t("qr") }), el("div", { id: "qr" }, qr(uri)));
    out.replaceChildren(...blocks);
  }

  async function scan() {
    const box = $("#scan-out");
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const r = tab ? await chrome.runtime.sendMessage({ type: "scan", tabId: tab.id }) : null;
    if (!r || !r.ok || !r.result) { box.textContent = t("scanFail"); return; }
    box.textContent = r.result.n ? t("scanned", Object.fromEntries(Object.entries(r.result).map(([k, v]) => [k, String(v)]))) : t("scanNone");
  }

  async function setAuto(on) {
    try {
      if (on) await chrome.permissions.request(EVERY_PAGE); else await chrome.permissions.remove(EVERY_PAGE);
    } finally {
      const r = await chrome.runtime.sendMessage({ type: "syncAuto" });
      $("#auto").checked = !!(r && r.auto);
    }
  }

  async function start() {
    const s = await chrome.storage.local.get({ network: "main", lang: "auto" });
    network = s.network;
    lang = s.lang === "auto" ? E.pickLang(chrome.i18n.getUILanguage()) : s.lang;
    if (params.get("lang")) lang = E.pickLang(params.get("lang"));
    $("#network").value = network;
    $("#lang").value = s.lang;
    $("#auto").checked = await chrome.permissions.contains(EVERY_PAGE);
    applyLang();
    if (params.has("uri")) {
      $("#scan").hidden = true;
      $("#link").value = params.get("uri");
    }
    if (params.has("invoice")) { $("#invoice").value = params.get("invoice"); $("#inv-box").open = true; }
    if ($("#link").value) check();

    $("#check").addEventListener("click", check);
    $("#link").addEventListener("input", check);
    $("#invoice").addEventListener("input", check);
    $("#scan").addEventListener("click", scan);
    $("#auto").addEventListener("change", (ev) => setAuto(ev.target.checked));
    $("#network").addEventListener("change", async (ev) => { network = ev.target.value; await chrome.storage.local.set({ network }); check(); });
    $("#lang").addEventListener("change", async (ev) => {
      await chrome.storage.local.set({ lang: ev.target.value });
      lang = ev.target.value === "auto" ? E.pickLang(chrome.i18n.getUILanguage()) : ev.target.value;
      applyLang();
      check();
    });
  }
  start();
})();
