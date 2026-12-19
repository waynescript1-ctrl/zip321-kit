/*
 * lint.js - the kit's `zip321 lint` (zip321/lint.py) for the browser extension,
 * plus the verdict a badge shows: OK, WARN or BAD.
 *
 * lint() is a port of zip321/lint.py: the parser stops at the first error, so
 * the offending parameter is set aside and the link parsed again, and every
 * independent problem is listed. tests/test_extension.py runs it and the Python
 * lint on every conformance vector and requires the same codes and parameters.
 *
 * assess() adds what a web page can tell on top of the link itself: several
 * recipients in one link, and an amount written next to the link that differs
 * from the amount inside it (a misplaced decimal point is BAD).
 * MIT License.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory(require("./zip321.js"), require("./invoice.js"), require("./i18n.js"), require("./kit-warnings.js"));
  } else {
    root.Zip321Ext = factory(root.Zip321, root.Zip321Invoice, root.Zip321I18N, root.Zip321KitWarnings);
  }
})(typeof self !== "undefined" ? self : this, function (Z, INV, I18N, KIT) {
  "use strict";

  // ------------------------------------------------------------ lint (zip321/lint.py)
  const ADDRESS_CONTENT = ["INVALID_ADDRESS", "SPROUT_NOT_ALLOWED", "NETWORK_MISMATCH", "MIXED_NETWORKS"];
  const FATAL = ["NOT_ZCASH_URI", "AUTHORITY_NOT_ALLOWED", "EMPTY_REQUEST", "NO_PAYMENTS", "EMPTY_ADDRESS", "ADDRESS_SYNTAX"];
  const INDEX_RE = /\.([0-9]+)$/;

  function parts(uri) {
    const q = uri.indexOf("?");
    return q < 0 ? [uri, null] : [uri.slice(0, q), uri.slice(q + 1).split("&")];
  }
  function join(head, ps) { return ps === null ? head : head + "?" + ps.join("&"); }
  function suffixOf(k) { const m = INDEX_RE.exec(k); return m ? m[0] : ""; }

  function setAside(uri, err) {
    const [head, ps] = parts(uri);
    if (ps === null || !err.param) return null;
    const keyOf = ps.map((p) => { const e = p.indexOf("="); return (e < 0 ? p : p.slice(0, e)).toLowerCase(); });
    const target = err.param.toLowerCase();
    let keep;
    if (err.code === "MISSING_ADDRESS") {
      const sfx = suffixOf(target);
      keep = ps.filter((p, i) => suffixOf(keyOf[i]) !== sfx);
    } else {
      const hits = [];
      keyOf.forEach((k, i) => { if (k === target) hits.push(i); });
      if (!hits.length) return null;
      const drop = hits[hits.length - 1];
      keep = ps.slice(0, drop).concat(ps.slice(drop + 1));
    }
    const next = join(head, keep);
    return next === uri ? null : next;
  }

  function lint(uri, opts) {
    opts = opts || {};
    const network = opts.network || null, maxErrors = opts.maxErrors || 20;
    const report = { uri, ok: true, errors: [], warnings: [], request: null, addressChecksOff: false };
    let current = uri, check = true;
    while (report.errors.length < maxErrors) {
      let req;
      try {
        req = Z.parse(current, { network: check ? network : null, checkAddresses: check });
      } catch (e) {
        if (!(e instanceof Z.Zip321Error)) throw e;
        report.errors.push({ code: e.code, param: e.param, detail: e.detail, afterFix: report.errors.length > 0 });
        if (FATAL.includes(e.code)) break;
        if (ADDRESS_CONTENT.includes(e.code)) {
          if (!check) break;
          check = false;
          report.addressChecksOff = true;
          continue;
        }
        const next = setAside(current, e);
        if (next === null) break;
        current = next;
        continue;
      }
      if (!report.errors.length) report.request = req;
      break;
    }
    report.ok = report.errors.length === 0;
    if (report.ok) {
      const req = report.request, w = report.warnings;
      for (const p of req.payments) {
        const sfx = p.index === 0 ? "" : "." + p.index;
        if (p.memo !== null) w.push({ code: "MEMO_IS_PUBLIC", param: "memo" + sfx, detail: null });
        for (const k of Object.keys(p.other)) w.push({ code: "UNKNOWN_PARAM_IGNORED", param: k, detail: null });
      }
      for (const t of Z.textSafetyIssues(req)) w.push({ code: t.code, param: t.param, detail: t.detail });
      if (req.payments.length === 1 && parts(uri)[0].slice(6) === "") w.push({ code: "ADDRESS_NOT_IN_PATH", param: "address", detail: null });
      if (network === null) w.push({ code: "NO_NETWORK_CHECK", param: null, detail: null });
    }
    return report;
  }

  // ------------------------------------------------------------ amount written next to a link
  // "1.5 ZEC", "ZEC 1.5", "1,5 ZEC", "ⓩ1.5" -> zatoshi (BigInt), or null when the text names no single amount.
  const AMOUNT_IN_TEXT = /(?:(?:ZEC|ⓩ)\s*([0-9][0-9 ,.]*[0-9]|[0-9]))|(?:([0-9][0-9 ,.]*[0-9]|[0-9])\s*(?:ZEC|ⓩ))/gi;
  function amountInText(text) {
    if (!text) return null;
    const found = new Set();
    for (const m of String(text).matchAll(AMOUNT_IN_TEXT)) {
      let s = (m[1] || m[2]).replace(/ /g, "");
      if (s.includes(",") && s.includes(".")) s = s.replace(/,/g, "");
      else if (/^[0-9]{1,3}(,[0-9]{3})+$/.test(s)) s = s.replace(/,/g, "");
      else s = s.replace(",", ".");
      try { found.add(Z.parseAmount(s).toString()); } catch (e) { if (!(e instanceof Z.Zip321Error)) throw e; }
    }
    return found.size === 1 ? BigInt(Array.from(found)[0]) : null;
  }

  // ------------------------------------------------------------ verdict
  const INFO = ["MEMO_IS_PUBLIC", "NO_NETWORK_CHECK", "ADDRESS_NOT_IN_PATH"];

  /** {status: "ok"|"warn"|"bad", report, findings: [{code, level, param, detail, values}]} */
  function assess(uri, opts) {
    opts = opts || {};
    const report = lint(uri, { network: opts.network || null });
    const findings = [];
    for (const e of report.errors) findings.push({ code: e.code, level: "bad", param: e.param, detail: e.detail, values: {}, afterFix: e.afterFix });
    for (const w of report.warnings) findings.push({ code: w.code, level: INFO.includes(w.code) ? "info" : "warn", param: w.param, detail: w.detail, values: {} });
    const req = report.request;
    if (req && req.payments.length > 1) {
      findings.push({ code: "MULTIPLE_RECIPIENTS", level: "warn", param: null, detail: null, values: { n: String(req.payments.length) } });
    }
    if (req && req.payments.length === 1 && req.payments[0].amountZat !== null && opts.linkText) {
      const shown = amountInText(opts.linkText), got = req.payments[0].amountZat;
      if (shown !== null && shown !== got) {
        const shift = INV.decimalShift(shown, got);
        const values = { text: Z.formatAmount(shown), got: Z.formatAmount(got) };
        if (shift) findings.push({ code: "AMOUNT_TEXT_SHIFT", level: "bad", param: "amount", detail: null, values: Object.assign(values, { factor: shift[0].toString(), dir: shift[1] }) });
        else findings.push({ code: "AMOUNT_TEXT_DIFFERS", level: "warn", param: "amount", detail: null, values });
      }
    }
    if (opts.guard) {
      for (const g of opts.guard(uri, req) || []) findings.push(g);
    }
    const status = findings.some((f) => f.level === "bad") ? "bad" : findings.some((f) => f.level === "warn") ? "warn" : "ok";
    return { status, report, findings };
  }

  // ------------------------------------------------------------ messages
  const LANGS = ["en", "ru", "kk"];
  function pickLang(tag) {
    const l = String(tag || "en").toLowerCase().slice(0, 2);
    return LANGS.includes(l) ? l : "en";
  }

  const EXT = {
    MULTIPLE_RECIPIENTS: {
      en: "This link pays {n} recipients at once. Check every address and amount, not only the first.",
      ru: "Эта ссылка платит сразу {n} получателям. Проверьте каждый адрес и сумму, а не только первый.",
      kk: "Бұл сілтеме бірден {n} алушыға төлейді. Біріншісін ғана емес, әр мекенжай мен соманы тексеріңіз.",
    },
    AMOUNT_TEXT_SHIFT: {
      en: "The page says {text} ZEC, the link asks {got} ZEC, {factor}× {dir}: a misplaced decimal point. Do not pay before you check.",
      ru: "На странице написано {text} ZEC, а ссылка просит {got} ZEC — в {factor} раз {dir}: запятая не на месте. Не платите, пока не проверите.",
      kk: "Бетте {text} ZEC деп жазылған, ал сілтеме {got} ZEC сұрайды — {factor} есе {dir}: үтір орнында емес. Тексермей төлемеңіз.",
    },
    AMOUNT_TEXT_DIFFERS: {
      en: "The page says {text} ZEC, the link asks {got} ZEC.",
      ru: "На странице написано {text} ZEC, а ссылка просит {got} ZEC.",
      kk: "Бетте {text} ZEC деп жазылған, ал сілтеме {got} ZEC сұрайды.",
    },
    NO_NETWORK_CHECK: {
      en: "The network was not checked: the setting is \"any network\".",
      ru: "Сеть не проверялась: в настройках выбрана «любая сеть».",
      kk: "Желі тексерілмеді: баптауда «кез келген желі» таңдалған.",
    },
  };
  const DIR = { more: { en: "more", ru: "больше", kk: "көп" }, less: { en: "less", ru: "меньше", kk: "аз" } };

  const UI = {
    en: {
      title: "ZIP 321 check", ok: "looks fine", warn: "check before paying", bad: "do not pay",
      linkLabel: "Payment link (zcash:…) or text that contains one", invoiceLabel: "Invoice (JSON), to compare with the link",
      check: "Check", scan: "Mark links on this page", auto: "Mark links on every page automatically",
      network: "Network", netMain: "Mainnet", netTest: "Testnet", netAny: "Any", language: "Language", langAuto: "Browser",
      payment: "Payment", address: "Address", amount: "Amount", memo: "Memo", label: "Label", message: "Message",
      memoBinary: "binary, {n} bytes", findings: "Findings", noFindings: "Nothing suspicious found.",
      invoice: "Link vs invoice", invoiceBad: "The invoice cannot be used", invMatch: "The link matches the invoice", invNoMatch: "The link does not match the invoice — do not pay",
      qr: "QR code of this exact link", qrTooLong: "Too long for a QR code.",
      empty: "Paste a zcash: link, or right-click a link on a page and choose \"Check ZIP 321 link\".",
      scanned: "{n} zcash: link(s): {ok} OK, {warn} WARN, {bad} BAD.", scanNone: "No zcash: links on this page.",
      scanFail: "This page cannot be checked: browser pages and the extension store are closed to extensions.",
      privacy: "Everything is checked inside this browser. Nothing is sent anywhere.",
      menuCheck: "Check ZIP 321 link", menuScan: "Mark ZIP 321 links on this page", afterFix: "found after setting the problems above aside",
    },
    ru: {
      title: "Проверка ZIP 321", ok: "всё в порядке", warn: "проверьте перед оплатой", bad: "не платите",
      linkLabel: "Платёжная ссылка (zcash:…) или текст, где она есть", invoiceLabel: "Счёт (JSON), чтобы сверить со ссылкой",
      check: "Проверить", scan: "Отметить ссылки на этой странице", auto: "Отмечать ссылки на всех страницах автоматически",
      network: "Сеть", netMain: "Mainnet", netTest: "Testnet", netAny: "Любая", language: "Язык", langAuto: "Как в браузере",
      payment: "Платёж", address: "Адрес", amount: "Сумма", memo: "Мемо", label: "Метка", message: "Сообщение",
      memoBinary: "двоичные данные, {n} байт", findings: "Что найдено", noFindings: "Ничего подозрительного не найдено.",
      invoice: "Ссылка и счёт", invoiceBad: "Счёт нельзя использовать", invMatch: "Ссылка совпадает со счётом", invNoMatch: "Ссылка не совпадает со счётом — не платите",
      qr: "QR-код именно этой ссылки", qrTooLong: "Слишком длинная для QR-кода.",
      empty: "Вставьте ссылку zcash: или нажмите правой кнопкой на ссылку на странице и выберите «Проверить ссылку ZIP 321».",
      scanned: "Ссылок zcash: — {n}: OK {ok}, WARN {warn}, BAD {bad}.", scanNone: "На этой странице нет ссылок zcash:.",
      scanFail: "Эту страницу проверить нельзя: страницы браузера и магазин расширений закрыты для расширений.",
      privacy: "Всё проверяется внутри браузера. Ничего никуда не отправляется.",
      menuCheck: "Проверить ссылку ZIP 321", menuScan: "Отметить ссылки ZIP 321 на странице", afterFix: "найдено после того, как предыдущие проблемы отложены",
    },
    kk: {
      title: "ZIP 321 тексеруі", ok: "бәрі дұрыс", warn: "төлемес бұрын тексеріңіз", bad: "төлемеңіз",
      linkLabel: "Төлем сілтемесі (zcash:…) немесе ол бар мәтін", invoiceLabel: "Шот (JSON), сілтемемен салыстыру үшін",
      check: "Тексеру", scan: "Осы беттегі сілтемелерді белгілеу", auto: "Барлық беттегі сілтемелерді автоматты түрде белгілеу",
      network: "Желі", netMain: "Mainnet", netTest: "Testnet", netAny: "Кез келген", language: "Тіл", langAuto: "Браузердегідей",
      payment: "Төлем", address: "Мекенжай", amount: "Сома", memo: "Мемо", label: "Белгі", message: "Хабарлама",
      memoBinary: "екілік деректер, {n} байт", findings: "Табылғаны", noFindings: "Күдікті ештеңе табылмады.",
      invoice: "Сілтеме мен шот", invoiceBad: "Шотты пайдалану мүмкін емес", invMatch: "Сілтеме шотқа сәйкес", invNoMatch: "Сілтеме шотқа сәйкес емес — төлемеңіз",
      qr: "Дәл осы сілтеменің QR-коды", qrTooLong: "QR-код үшін тым ұзын.",
      empty: "zcash: сілтемесін қойыңыз немесе беттегі сілтемені тінтуірдің оң жағымен басып, «ZIP 321 сілтемесін тексеру» таңдаңыз.",
      scanned: "zcash: сілтемелері — {n}: OK {ok}, WARN {warn}, BAD {bad}.", scanNone: "Бұл бетте zcash: сілтемелері жоқ.",
      scanFail: "Бұл бетті тексеру мүмкін емес: браузер беттері мен кеңейтімдер дүкені кеңейтімдерге жабық.",
      privacy: "Барлығы осы браузердің ішінде тексеріледі. Ештеңе ешқайда жіберілмейді.",
      menuCheck: "ZIP 321 сілтемесін тексеру", menuScan: "Беттегі ZIP 321 сілтемелерін белгілеу", afterFix: "алдыңғы мәселелер шетке қойылғаннан кейін табылды",
    },
  };

  function fill(text, values) {
    for (const [k, v] of Object.entries(values || {})) text = text.split("{" + k + "}").join(v);
    return text;
  }
  function ui(key, lang, values) { return fill((UI[lang] || UI.en)[key] || UI.en[key] || key, values); }

  /** One finding in plain words, in `lang`. */
  function message(f, lang) {
    const tr = EXT[f.code] || I18N.ERRORS[f.code] || I18N.TEXTWARN[f.code] || (KIT && KIT[f.code]) || (f.text ? { en: f.text } : null);
    let text = tr ? tr[lang] || tr.en : f.code;
    const values = Object.assign({}, f.values);
    if (values.dir) values.dir = DIR[values.dir][lang] || DIR[values.dir].en;
    text = fill(text, values);
    return text;
  }

  /** Lines for a tooltip: the verdict, then each finding with its parameter and detail. */
  function describe(result, lang) {
    const lines = [ui("title", lang) + ": " + result.status.toUpperCase() + " — " + ui(result.status, lang)];
    for (const f of result.findings) {
      if (f.level === "info" && f.code !== "MEMO_IS_PUBLIC") continue;
      const mark = f.level === "bad" ? "✕" : f.level === "warn" ? "!" : "i";
      const where = f.param ? " [" + f.param + "]" : "";
      const detail = f.detail ? " (" + f.detail + ")" : "";
      lines.push(mark + where + " " + message(f, lang) + detail);
    }
    return lines;
  }

  return { lint, assess, amountInText, setAside, message, describe, ui, pickLang, LANGS, EXT, UI };
});
