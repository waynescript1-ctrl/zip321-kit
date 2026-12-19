/* Page logic. Everything is built with textContent / DOM nodes; no user input is ever parsed as HTML. */
(function () {
  "use strict";
  const Z = window.Zip321;
  const { I18N, ERRORS } = window.Zip321I18N;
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
  }
  $$(".lang button").forEach((b) => b.addEventListener("click", () => { lang = b.dataset.lang; applyLang(); }));

  // ---------------------------------------------------------- tabs
  function showTab(which) {
    $("#tab-create").setAttribute("aria-selected", String(which === "create"));
    $("#tab-check").setAttribute("aria-selected", String(which === "check"));
    $("#panel-create").hidden = which !== "create";
    $("#panel-check").hidden = which !== "check";
  }
  $("#tab-create").addEventListener("click", () => showTab("create"));
  $("#tab-check").addEventListener("click", () => showTab("check"));
  $("#network").addEventListener("change", () => { update(); check(); });
  const network = () => $("#network").value || null;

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
    } catch (e) {
      currentSvg = "";
      box.replaceChildren();
      $("#qr-error").hidden = false;
      $("#download").hidden = true;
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
    const a = el("a", { href: URL.createObjectURL(new Blob([currentSvg], { type: "image/svg+xml" })), download: "zcash-payment-qr.svg" });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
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
    try { return new TextDecoder("utf-8", { fatal: true }).decode(m) + "  (" + m.length + " " + t("bytes") + ")"; }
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
    const blocks = [el("h3", { class: "good", text: "✓ " + t("valid") })];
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
    out.replaceChildren(el("div", { class: "verdict good-box" }, blocks));
  }

  // ---------------------------------------------------------- start
  addRecipient();
  applyLang();
})();
