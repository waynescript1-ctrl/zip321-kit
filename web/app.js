/* Page logic. Everything is built with textContent / DOM nodes; no user input is ever parsed as HTML. */
(function () {
  "use strict";
  const Z = window.Zip321;
  const { I18N, ERRORS, INVOICE, TEXTWARN } = window.Zip321I18N;
  const INV = window.Zip321Invoice;
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  let lang = (navigator.language || "en").slice(0, 2);
  if (!I18N[lang]) lang = "en";
  const t = (k) => (I18N[lang][k] !== undefined ? I18N[lang][k] : I18N.en[k]);
  const explain = (code) => (ERRORS[code] ? ERRORS[code][lang] || ERRORS[code].en : code);

  function el(tag, props, children) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else n.setAttribute(k, v);
    }
    for (const c of [].concat(children || [])) if (c != null) n.append(c);
    return n;
  }

  // ---------------------------------------------------------- i18n
  function applyLang() {
    document.documentElement.lang = lang;
    $$("[data-i18n]").forEach((n) => { if (!n.classList.contains("bad")) n.textContent = t(n.dataset.i18n); });
    $$("[data-i18n-ph]").forEach((n) => { n.placeholder = t(n.dataset.i18nPh); });
    $$(".lang button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === lang)));
    const ul = $("#privacy");
    ul.replaceChildren(...t("privacy").map((p) => el("li", { text: p })));
    renumber();
    update();
    check();
    compare();
  }
  $$(".lang button").forEach((b) => b.addEventListener("click", () => { lang = b.dataset.lang; applyLang(); }));

  // ---------------------------------------------------------- tabs
  const TABS = ["create", "check", "invoice"];
  function showTab(which) {
    for (const name of TABS) {
      $("#tab-" + name).setAttribute("aria-selected", String(which === name));
      $("#panel-" + name).hidden = which !== name;
    }
    $(".net").hidden = which === "invoice"; // the invoice names its own network
    $$(".shield").forEach((n) => { n.hidden = which === "invoice"; });
  }
  for (const name of TABS) $("#tab-" + name).addEventListener("click", () => showTab(name));
  $("#network").addEventListener("change", () => { update(); check(); });
  const network = () => $("#network").value || null;
  $("#shielded-only").addEventListener("change", () => { update(); check(); });
  const shieldedOnly = () => $("#shielded-only").checked;
  $("#require-orchard").addEventListener("change", () => { update(); check(); });
  const requireOrchard = () => $("#require-orchard").checked;
  // why a recipient fails the shielded-only guard, or null if it passes
  function shieldedProblem(info) {
    const parts = Z.transparentParts(info);
    if (!parts.length) return null;
    return info.kind === "unified" ? t("shUaTransparent").replace("{r}", parts.join(", ")) : t("shTransparent");
  }
  // every guard the recipient fails (shielded only, require Orchard), joined; null if none is on or it passes them
  function guardProblem(info) {
    const out = [];
    const sp = shieldedOnly() ? shieldedProblem(info) : null;
    if (sp) out.push(sp);
    if (requireOrchard() && !info.hasOrchard) out.push(t("shNoOrchard"));
    return out.length ? out.join(" ") : null;
  }
  // text safety warnings (memo, label, message) as a block of lines
  const textWarnText = (w) => { const tr = TEXTWARN[w.code]; return tr[lang] || tr.en; };
  function textWarnBlock(warnings) {
    if (!warnings.length) return null;
    return el("div", { class: "text-warnings" }, [el("h4", { class: "bad", text: "⚠ " + t("textWarnTitle") })].concat(warnings.map((w) =>
      el("p", { class: "text-warn" }, [t("payment") + " " + w.payment + ", ", el("code", { text: w.param }), ": " + textWarnText(w) + " ", el("code", { text: "[" + w.detail + "]" })]))));
  }

  // ---------------------------------------------------------- recipients
  function addRecipient() {
    const node = $("#recipient-tpl").content.firstElementChild.cloneNode(true);
    $$("[data-i18n]", node).forEach((n) => { n.textContent = t(n.dataset.i18n); });
    $$("[data-i18n-ph]", node).forEach((n) => { n.placeholder = t(n.dataset.i18nPh); });
    $(".remove", node).addEventListener("click", () => { node.remove(); renumber(); update(); });
    $$("input, textarea", node).forEach((i) => i.addEventListener("input", update));
    $("#recipients").append(node);
    renumber();
    return node;
  }
  function renumber() {
    const rows = $$("#recipients .recipient");
    rows.forEach((r, i) => {
      $(".num", r).textContent = rows.length > 1 ? String(i + 1) : "";
      $(".remove", r).hidden = rows.length === 1;
    });
  }
  $("#add").addEventListener("click", () => { addRecipient(); update(); });

  function setHint(row, field, msg, bad) {
    const h = $(`.hint[data-for="${field}"]`, row);
    if (!h) return;
    h.classList.toggle("bad", !!bad);
    if (msg == null) { h.textContent = h.dataset.i18n ? t(h.dataset.i18n) : ""; h.classList.remove("ok"); }
    else h.textContent = msg;
  }

  function describe(info) {
    let s = t("kind_" + info.kind) + ", " + t("net_" + info.network);
    if (info.kind === "unified") s += " (" + t("receivers") + ": " + info.receivers.join(", ") + ")";
    return s + " — " + (info.canReceiveMemo ? t("memoOk") : t("memoNo"));
  }

  // ---------------------------------------------------------- create
  let currentUri = "";
  function update() {
    const rows = $$("#recipients .recipient");
    const payments = [];
    let fieldError = false;
    rows.forEach((row) => {
      const v = (n) => $(`[name="${n}"]`, row).value;
      const address = v("address").trim();
      const amount = v("amount").trim();
      const memo = v("memo");
      const p = { address };
      // address
      const ah = $('.hint[data-for="address"]', row);
      ah.classList.remove("bad", "ok");
      ah.textContent = "";
      let info = null;
      if (address) {
        try {
          info = Z.decodeAddress(address);
          if (network() && info.network !== network()) throw new Z.Zip321Error("NETWORK_MISMATCH");
          ah.textContent = describe(info);
          ah.classList.add("ok");
          const sp = guardProblem(info);
          if (sp) { ah.textContent = describe(info) + ". " + sp; ah.classList.replace("ok", "bad"); fieldError = true; }
        } catch (e) { ah.textContent = explain(e.code); ah.classList.add("bad"); fieldError = true; }
      }
      // amount
      setHint(row, "amount", null);
      if (amount) {
        try { p.amountZat = Z.parseAmount(amount); } catch (e) { setHint(row, "amount", explain(e.code), true); fieldError = true; }
      }
      // memo
      const bytes = new TextEncoder().encode(memo).length;
      $(".count", row).textContent = memo ? `${bytes} / 512 ${t("bytes")}` : "";
      setHint(row, "memo", null);
      if (memo) {
        p.memo = memo;
        if (bytes > 512) { setHint(row, "memo", explain("MEMO_TOO_LONG"), true); fieldError = true; }
        else if (info && !info.canReceiveMemo) { setHint(row, "memo", explain("MEMO_ON_TRANSPARENT"), true); fieldError = true; }
      }
      if (v("label")) p.label = v("label");
      if (v("message")) p.message = v("message");
      payments.push(p);
    });

    const outErr = $("#out-error");
    outErr.hidden = true;
    const anyAddress = payments.some((p) => p.address);
    $("#out-empty").hidden = anyAddress;
    if (!anyAddress || fieldError) { $("#out").hidden = true; currentUri = ""; return; }
    try {
      currentUri = Z.build(payments, { network: network() });
    } catch (e) {
      if (!(e instanceof Z.Zip321Error)) throw e;
      $("#out").hidden = true;
      currentUri = "";
      outErr.hidden = false;
      outErr.replaceChildren(el("strong", { text: explain(e.code) }), el("div", { class: "muted", text: e.code + (e.param ? " · " + e.param : "") }));
      return;
    }
    $("#out").hidden = false;
    $("#uri").textContent = currentUri;
    $("#open").setAttribute("href", currentUri);
    renderQr(currentUri);
  }

  function qrSvg(text) {
    const qr = qrcodegen.QrCode.encodeText(text, qrcodegen.QrCode.Ecc.MEDIUM);
    const border = 4, n = qr.size, dim = n + 2 * border;
    const parts = [];
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (qr.getModule(x, y)) parts.push(`M${x + border},${y + border}h1v1h-1z`);
    return '<?xml version="1.0" encoding="UTF-8"?>\n' +
      `<svg xmlns="http://www.w3.org/2000/svg" version="1.1" viewBox="0 0 ${dim} ${dim}" width="${dim * 8}" height="${dim * 8}" shape-rendering="crispEdges">\n` +
      '<rect width="100%" height="100%" fill="#FFFFFF"/>\n' + `<path d="${parts.join(" ")}" fill="#000000"/>\n</svg>\n`;
  }
  let currentSvg = "";
  function renderQr(uri) {
    const box = $("#qr");
    try {
      currentSvg = qrSvg(uri);
      // the SVG string is generated above from numbers only; parse it as XML, not HTML
      const doc = new DOMParser().parseFromString(currentSvg, "image/svg+xml");
      box.replaceChildren(document.importNode(doc.documentElement, true));
      $("#qr-error").hidden = true;
      $("#download").hidden = false;
      $("#download-png").hidden = false;
    } catch (e) {
      currentSvg = "";
      box.replaceChildren();
      $("#qr-error").hidden = false;
      $("#download").hidden = true;
      $("#download-png").hidden = true;
    }
  }

  $("#copy").addEventListener("click", async () => {
    const b = $("#copy");
    try { await navigator.clipboard.writeText(currentUri); } catch (e) {
      const r = document.createRange(); r.selectNodeContents($("#uri"));
      const s = getSelection(); s.removeAllRanges(); s.addRange(r); document.execCommand("copy");
    }
    b.textContent = t("copied");
    setTimeout(() => { b.textContent = t("copy"); }, 1200);
  });
  $("#download").addEventListener("click", () => {
    if (!currentSvg) return;
    const a = el("a", { href: URL.createObjectURL(new Blob([currentSvg], { type: "image/svg+xml" })), download: Z.qrFileName(currentUri, "svg") });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
  // PNG: the same QR matrix drawn on a canvas, 8 px per module, 4-module white border (as zip321/qr.py qr_png)
  function qrPngDataUrl(text) {
    const qr = qrcodegen.QrCode.encodeText(text, qrcodegen.QrCode.Ecc.MEDIUM);
    const border = 4, scale = 8, dim = (qr.size + 2 * border) * scale;
    const c = document.createElement("canvas");
    c.width = c.height = dim;
    const g = c.getContext("2d");
    g.fillStyle = "#FFFFFF"; g.fillRect(0, 0, dim, dim);
    g.fillStyle = "#000000";
    for (let y = 0; y < qr.size; y++) for (let x = 0; x < qr.size; x++) if (qr.getModule(x, y)) g.fillRect((x + border) * scale, (y + border) * scale, scale, scale);
    return c.toDataURL("image/png");
  }
  $("#download-png").addEventListener("click", () => {
    if (!currentUri) return;
    const a = el("a", { href: qrPngDataUrl(currentUri), download: Z.qrFileName(currentUri, "png") });
    document.body.append(a); a.click(); a.remove();
  });

  // ---------------------------------------------------------- check
  const EXAMPLES = [
    ["ZIP 321 #2", "zcash:?address=tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU&amount=123.456&address.1=ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez&amount.1=0.789&memo.1=VGhpcyBpcyBhIHVuaWNvZGUgbWVtbyDinKjwn6aE8J-PhvCfjok"],
    ["memo → t-addr", "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1&memo=SGk"],
    ["memo=…==", "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?memo=SGk="],
    ["amount ×2", "zcash:?amount=1.234&amount=2.345&address=tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"],
    ["amount=50,00", "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=50,00"],
    ["req-", "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1&req-futurefeature=1"],
  ];
  $("#examples").replaceChildren(...EXAMPLES.map(([name, uri]) => {
    const b = el("button", { type: "button", class: "link", text: name });
    b.addEventListener("click", () => { $("#check-input").value = uri; check(); });
    return b;
  }));
  const DANGER = "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30";
  const syncDanger = () => { $("#danger-note").hidden = $("#check-input").value.trim() !== DANGER; };
  $("#danger").addEventListener("click", () => { $("#check-input").value = DANGER; check(); syncDanger(); });
  $("#check-input").addEventListener("input", () => { check(); syncDanger(); });

  function memoText(m) {
    if (!m.length) return "(0 " + t("bytes") + ")";
    try { return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(m) + "  (" + m.length + " " + t("bytes") + ")"; }
    catch (e) { return t("memoBinary") + ": " + Z._internal.hex(m) + "  (" + m.length + " " + t("bytes") + ")"; }
  }

  function check() {
    const out = $("#check-out");
    const uri = $("#check-input").value.trim();
    if (!uri) { out.replaceChildren(); return; }
    let req;
    try { req = Z.parse(uri, { network: network() }); } catch (e) {
      if (!(e instanceof Z.Zip321Error)) throw e;
      const rows = [el("h3", { class: "bad", text: "✗ " + t("invalid") }), el("p", { class: "explain", text: explain(e.code) })];
      if (e.param) rows.push(el("p", {}, [el("span", { class: "muted", text: t("where") + ": " }), el("code", { text: e.param })]));
      rows.push(el("p", { class: "muted small", text: t("detail") + ": " + e.code + (e.detail ? " — " + e.detail : "") }));
      out.replaceChildren(el("div", { class: "verdict bad-box" }, rows));
      return;
    }
    const issues = shieldedOnly() ? Z.shieldedOnlyIssues(req) : [];
    const blocks = [el("h3", { class: "good", text: "✓ " + t("valid") })];
    if (issues.length) {
      blocks.push(el("h3", { class: "bad", text: "✗ " + t("shCheckBad") }));
      for (const i of issues) blocks.push(el("p", { class: "shield-issue", text: t("payment") + " " + i.payment + ": " + shieldedProblem(req.payments[i.payment - 1].info) }));
    }
    const noOrchard = requireOrchard() ? Z.requireOrchardIssues(req) : [];
    if (noOrchard.length) {
      blocks.push(el("h3", { class: "bad", text: "✗ " + t("orCheckBad") }));
      for (const i of noOrchard) blocks.push(el("p", { class: "shield-issue", text: t("payment") + " " + i.payment + ": " + t("shNoOrchard") + " (" + i.transparent.join(", ") + ")" }));
    }
    issues.push(...noOrchard);
    blocks.push(textWarnBlock(Z.textSafetyIssues(req)));
    let total = 0n;
    for (const p of req.payments) {
      const dl = el("dl");
      const add = (k, v, cls) => { dl.append(el("dt", { text: k }), el("dd", { class: cls || "", text: v })); };
      add(t("address"), p.address, "mono");
      add("", describe(p.info), "muted small");
      if (p.amountZat !== null) { add(t("amount"), Z.formatAmount(p.amountZat)); total += p.amountZat; }
      if (p.asset) add(t("asset"), p.asset.value.toString() + " " + t("units") + " · " + Z._internal.hex(p.asset.assetId).slice(0, 24) + "…", "mono");
      if (p.memo !== null) add(t("memo"), memoText(p.memo));
      if (p.label !== null) add(t("label"), p.label);
      if (p.message !== null) add(t("message"), p.message);
      const other = Object.entries(p.other);
      if (other.length) add(t("ignored"), other.map(([k, v]) => (v === null ? k : k + "=" + v)).join(", "), "muted");
      blocks.push(el("div", { class: "payment" }, [el("h4", { text: t("payment") + " " + (req.payments.indexOf(p) + 1) + (p.index ? "  (paramindex ." + p.index + ")" : "") }), dl]));
    }
    if (req.payments.length > 1) blocks.push(el("p", { class: "total", text: t("total") + ": " + Z.formatAmount(total) + " ZEC" }));
    out.replaceChildren(el("div", { class: "verdict " + (issues.length ? "bad-box" : "good-box") }, blocks));
  }

  // ---------------------------------------------------------- compare with an invoice
  // The same cases as zip321/vectors/invoice-vectors.json (extra-recipient-same-total,
  // amount-moved-between-recipients, ua-with-attacker-orchard, missing-zero); tests/test_web_js.py checks they stay equal.
  const INV_EXAMPLES = {
    "ex-extra": {
      uri: "zcash:?address=tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU&amount=0.9&address.1=tmH13Jfv1yrb7GzevhvMaYS61VPLxw8e8Yk&amount.1=0.1",
      invoice: { network: "test", payments: [{ address: "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU", amount: "1" }] },
    },
    "ex-moved": {
      uri: "zcash:?address=tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU&amount=2&address.1=tmASEZrd5JevqDoq4S6zxoetJ76ovMJLvme&amount.1=1",
      invoice: { network: "test", payments: [{ address: "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU", amount: "1" }, { address: "tmASEZrd5JevqDoq4S6zxoetJ76ovMJLvme", amount: "2" }] },
    },
    "ex-ua": {
      uri: "zcash:utest16qthv653jvfv6m2jdr83976pdyy2k4ff9d50wktx0s8lhg55ymrx6fwsgmja58adfcvqsy2492kzp996raxf72sqkk5v4sv3w2n4ql0kj7greyfkuyvz6ar7dk6mzxfn7ru57jg5wv3zuqhckcmrwculyhmgexsm4j8ptyy4cvjxmkd4?amount=1",
      invoice: { network: "test", payments: [{ address: "utest1nj700jw4dzv4ahjwh3cqf8d3zxu9ktyp6dz5lltl6ynnlwwjdqrscey5vu06n9x95mgurhthxlm8ju983zk09cpquc6gs7zmez56rqkcvs6jmalt98srfjsr8gzjvchu4967ufp7q26t9q2aj4ennu9346gz5caela5vrat8dq4wflp4", amount: "1" }] },
    },
    "ex-zero": {
      uri: "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=0.012",
      invoice: { network: "test", payments: [{ address: "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU", amount: "0.0012" }] },
    },
  };
  for (const [id, ex] of Object.entries(INV_EXAMPLES)) {
    $("#" + id).addEventListener("click", () => {
      $("#inv-uri").value = ex.uri;
      $("#inv-json").value = JSON.stringify(ex.invoice, null, 2);
      compare();
    });
  }
  $("#inv-uri").addEventListener("input", compare);
  $("#inv-json").addEventListener("input", compare);
  $("#inv-known").addEventListener("input", compare);
  $("#inv-file").addEventListener("change", (ev) => {
    const f = ev.target.files && ev.target.files[0];
    if (!f) return;
    const r = new FileReader();
    r.onload = () => { $("#inv-json").value = String(r.result); compare(); ev.target.value = ""; };
    r.readAsText(f);
  });

  const shortAddr = (a) => (a.length <= 22 ? a : a.slice(0, 12) + "…" + a.slice(-6));
  function compare() {
    const out = $("#inv-out");
    const uri = $("#inv-uri").value.trim();
    const json = $("#inv-json").value.trim();
    if (!uri && !json) { out.replaceChildren(); return; }
    if (!uri || !json) { out.replaceChildren(el("p", { class: "muted", text: t("invNeedBoth") })); return; }
    let report;
    const known = $("#inv-known").value.split(/[\s,;]+/).filter((x) => x);
    try { report = INV.checkInvoice(uri, json, known); } catch (e) {
      if (!(e instanceof INV.InvoiceError)) throw e;
      out.replaceChildren(el("div", { class: "verdict bad-box" }, [el("h3", { class: "bad", text: "✗ " + t("invBadInvoice") }), el("p", { class: "muted small", text: e.message })]));
      return;
    }
    const items = report.findings.map((f) => el("li", {
      class: f.ok ? "ok" : (INV.NOTE_CODES.includes(f.code) ? "note" : "bad"),
      text: INV.render(f, lang, INVOICE, ERRORS),
    }));
    const blocks = [el("h3", { class: report.ok ? "good" : "bad", text: (report.ok ? "✓ " : "✗ ") + t(report.ok ? "invMatch" : "invNoMatch") }), el("ul", { class: "findings" }, items)];
    blocks.push(textWarnBlock(report.warnings));
    if (report.rows.length) {
      const head = el("tr", {}, [t("invColLine"), t("invColInvoice"), "ZEC", t("invColLink"), "ZEC", t("invColStatus")].map((h) => el("th", { text: h })));
      const body = report.rows.map((r) => el("tr", { class: "st-" + r.status }, [
        el("td", { text: r.line === null ? "—" : String(r.line) }),
        el("td", { class: "mono", text: r.expected_address ? shortAddr(r.expected_address) : "—", title: r.expected_address || "" }),
        el("td", { class: "amt", text: r.expected_amount || "—" }),
        el("td", { class: "mono", text: r.actual_address ? shortAddr(r.actual_address) : "—", title: r.actual_address || "" }),
        el("td", { class: "amt", text: r.actual_amount || "—" }),
        el("td", { class: "st", text: t("st_" + r.status) }),
      ]));
      blocks.push(el("div", { class: "cmp-wrap" }, el("table", { class: "cmp" }, [el("thead", {}, head), el("tbody", {}, body)])));
    }
    out.replaceChildren(el("div", { class: "verdict " + (report.ok ? "good-box" : "bad-box") }, blocks));
  }

  // ---------------------------------------------------------- start
  addRecipient();
  applyLang();
})();
