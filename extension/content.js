/*
 * content.js - finds zcash: links on the page and puts a small OK / WARN / BAD
 * badge after each one; hovering the badge lists the reasons in kk/ru/en.
 * Runs in the extension's isolated world: the page cannot see or change the
 * checker. Reads the href attribute as written, not the browser-normalised URL.
 * Safe to inject more than once: a second run only rescans.
 */
(() => {
  "use strict";
  const E = globalThis.Zip321Ext;
  if (globalThis.__zip321Scanner) return globalThis.__zip321Scanner.scan();

  const COLORS = { ok: ["#e6f4ea", "#137333"], warn: ["#fef7e0", "#8a4b00"], bad: ["#fce8e6", "#b3261e"] };
  const MARK = { ok: "✓ OK", warn: "! WARN", bad: "✕ BAD" };
  const seen = new WeakMap(); // link -> {key, host}

  document.addEventListener("contextmenu", (ev) => {
    const a = ev.target && ev.target.closest ? ev.target.closest("a[href]") : null;
    const href = a ? a.getAttribute("href").trim() : "";
    globalThis.__zip321LastHref = /^zcash:/i.test(href) ? href : null;
  }, true);

  function badge(status, lines) {
    const host = document.createElement("span");
    host.setAttribute("data-zip321-badge", status);
    host.setAttribute("title", lines.join("\n"));
    host.setAttribute("role", "img");
    host.setAttribute("aria-label", lines.join(". "));
    host.style.cssText = "all: initial; display: inline-block; margin-left: 4px; vertical-align: baseline; cursor: help;";
    const root = host.attachShadow({ mode: "closed" });
    const b = document.createElement("span");
    b.textContent = MARK[status];
    const [bg, fg] = COLORS[status];
    Object.assign(b.style, {
      font: "600 11px/1.5 system-ui, -apple-system, 'Segoe UI', sans-serif", padding: "0 6px", borderRadius: "9px",
      background: bg, color: fg, border: "1px solid " + fg, whiteSpace: "nowrap",
    });
    root.appendChild(b);
    return host;
  }

  function guardHook() {
    const G = globalThis.Zip321Guard;
    return G && typeof G.extensionFindings === "function" ? (uri, req) => G.extensionFindings(uri, req) : null;
  }

  async function scan() {
    const s = await chrome.storage.local.get({ network: "main", lang: "auto" });
    const lang = s.lang === "auto" ? E.pickLang(chrome.i18n.getUILanguage()) : s.lang;
    const network = s.network === "any" ? null : s.network;
    const counts = { n: 0, ok: 0, warn: 0, bad: 0 };
    for (const a of document.querySelectorAll("a[href]")) {
      const href = a.getAttribute("href").trim();
      if (!/^zcash:/i.test(href)) continue;
      const text = [a.textContent, a.getAttribute("title"), a.getAttribute("aria-label")].filter(Boolean).join(" ");
      const key = [href, text, network, lang].join("\u0000");
      const old = seen.get(a);
      let status;
      if (old && old.key === key && old.host.isConnected) {
        status = old.status;
      } else {
        let result;
        try {
          result = E.assess(href, { network, linkText: text, guard: guardHook() });
        } catch (e) {
          result = { status: "bad", findings: [{ code: "CHECK_FAILED", level: "bad", text: String(e && e.message), values: {} }] };
        }
        status = result.status;
        const host = badge(status, E.describe(result, lang));
        if (old && old.host.isConnected) old.host.replaceWith(host);
        else a.insertAdjacentElement("afterend", host);
        a.setAttribute("data-zip321-status", status);
        seen.set(a, { key, host, status });
      }
      counts.n++;
      counts[status]++;
    }
    return counts;
  }

  let timer = null;
  const again = () => { clearTimeout(timer); timer = setTimeout(scan, 300); };
  new MutationObserver((records) => {
    const ours = records.every((r) => Array.from(r.addedNodes).concat(Array.from(r.removedNodes)).every((n) => n.nodeType === 1 && n.hasAttribute("data-zip321-badge"))
      && r.type === "childList");
    if (!ours) again();
  }).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ["href"] });
  chrome.storage.onChanged.addListener((c) => { if (c.network || c.lang) scan(); });

  globalThis.__zip321Scanner = { scan };
  return scan();
})();
