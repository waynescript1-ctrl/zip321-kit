// Headless end-to-end check of web/index.html opened from disk (file://).
// Usage: node --experimental-websocket tools/browser_check.js <chrome-or-edge-exe> [screenshot-dir]
// Starts the browser headless (no window), fills the form through the DevTools
// protocol, and asserts on the result. Exits non-zero on any failure or console error.
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const exe = process.argv[2];
const shots = process.argv[3];
// ZIP321_PAGE=dist/zip321-kit.html runs the same checks on the single-file build.
const page = "file:///" + path.resolve(__dirname, "..", process.env.ZIP321_PAGE || path.join("web", "index.html")).replace(/\\/g, "/");
const port = 9300 + Math.floor(Math.random() * 500);
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "zip321-browser-"));
const proc = spawn(exe, ["--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
  `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, "--window-size=1200,1500",
  ...(process.env.CI ? ["--no-sandbox"] : []), "about:blank"], { stdio: "ignore" });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws, id = 0;
const pending = new Map();
const consoleErrors = [];
function send(method, params) {
  return new Promise((resolve, reject) => {
    const i = ++id;
    pending.set(i, { resolve, reject });
    ws.send(JSON.stringify({ id: i, method, params: params || {} }));
  });
}
async function evaluate(expr) {
  const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error("page exception: " + JSON.stringify(r.exceptionDetails).slice(0, 400));
  return r.result.value;
}
async function shot(name) {
  if (!shots) return;
  const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true });
  fs.writeFileSync(path.join(shots, name), Buffer.from(r.data, "base64"));
}
function fill(sel, value, row) {
  return evaluate(`(() => { const r = document.querySelectorAll('#recipients .recipient')[${row || 0}];
    const n = r.querySelector('${sel}'); n.value = ${JSON.stringify(value)};
    n.dispatchEvent(new Event('input', { bubbles: true })); })()`);
}
const failures = [];
function expect(cond, msg) { if (!cond) failures.push(msg); console.log((cond ? "ok   " : "FAIL ") + msg); }

(async () => {
  let targets;
  for (let i = 0; i < 50; i++) {
    try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (targets.length) break; } catch (e) { /* not up yet */ }
    await sleep(200);
  }
  const target = targets.find((t) => t.type === "page");
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r));
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.reject(new Error(m.error.message)) : p.resolve(m.result); }
    if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") consoleErrors.push(JSON.stringify(m.params.args).slice(0, 300));
    if (m.method === "Runtime.exceptionThrown") consoleErrors.push(JSON.stringify(m.params.exceptionDetails).slice(0, 300));
    if (m.method === "Log.entryAdded" && m.params.entry.level === "error") consoleErrors.push(m.params.entry.text);
    if (m.method === "Network.requestWillBeSent" && !m.params.request.url.startsWith("file:") && !m.params.request.url.startsWith("data:") && !m.params.request.url.startsWith("blob:")) {
      consoleErrors.push("network request: " + m.params.request.url);
    }
  });
  await send("Runtime.enable"); await send("Log.enable"); await send("Page.enable"); await send("Network.enable");
  await send("Page.navigate", { url: page });
  await sleep(1500);

  expect(await evaluate("typeof Zip321 === 'object' && typeof qrcodegen === 'object'"), "scripts load from file:// under the CSP");
  await evaluate("document.querySelector('[data-lang=en]').click()");
  const ZS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez";
  await fill('[name="address"]', ZS);
  await fill('[name="amount"]', "0.1");
  await fill('[name="memo"]', "Order #42");
  await fill('[name="label"]', "Coffee shop");
  const uri = await evaluate("document.querySelector('#uri').textContent");
  expect(uri === `zcash:${ZS}?amount=0.1&memo=T3JkZXIgIzQy&label=Coffee%20shop`, "generator builds the expected URI: " + uri);
  expect(await evaluate("!!document.querySelector('#qr svg path') && document.querySelector('#qr svg path').getAttribute('d').length > 1000"), "QR SVG is rendered");
  expect((await evaluate("document.querySelector('.hint[data-for=address]').textContent")).includes("Sapling"), "address is recognised as Sapling");
  await shot("create-en.png");

  // PNG download: capture the link the button clicks, then read the PNG back and compare it with the QR matrix
  const png = await evaluate(`(async () => {
    let got = null;
    const orig = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () { got = { href: this.href, download: this.download }; };
    try { document.querySelector('#download-png').click(); } finally { HTMLAnchorElement.prototype.click = orig; }
    if (!got) return null;
    const img = new Image(); img.src = got.href; await img.decode();
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
    const g = c.getContext('2d'); g.drawImage(img, 0, 0);
    const px = g.getImageData(0, 0, c.width, c.height).data;
    const uri = document.querySelector('#uri').textContent;
    const qr = qrcodegen.QrCode.encodeText(uri, qrcodegen.QrCode.Ecc.MEDIUM);
    let bad = 0;
    for (let y = -4; y < qr.size + 4; y++) for (let x = -4; x < qr.size + 4; x++) {
      const dark = x >= 0 && y >= 0 && x < qr.size && y < qr.size && qr.getModule(x, y);
      const v = px[(((y + 4) * 8 + 4) * c.width + (x + 4) * 8 + 4) * 4];
      if (v !== (dark ? 0 : 255)) bad++;
    }
    return { download: got.download, expected: Zip321.qrFileName(uri, 'png'), prefix: got.href.slice(0, 22), width: img.width, size: qr.size, bad };
  })()`);
  expect(png && png.prefix === "data:image/png;base64,", "PNG download is a data: URL made on the page (no network)");
  expect(png && /^zcash-payment-[0-9a-f]{8}\.png$/.test(png.download) && png.download === png.expected, "PNG file name carries the URI hash: " + (png && png.download));
  expect(png && png.width === (png.size + 8) * 8 && png.bad === 0, "PNG pixels equal the QR matrix" + (png ? ` (${png.bad} wrong modules)` : ""));

  await fill('[name="address"]', "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC");
  expect((await evaluate("document.querySelector('.hint[data-for=memo]').textContent")).includes("Transparent addresses"), "memo to transparent address is explained");
  expect(await evaluate("document.querySelector('#out').hidden"), "no link is shown while the form is invalid");
  await fill('[name="memo"]', "");
  await fill('[name="amount"]', "1,5");
  expect((await evaluate("document.querySelector('.hint[data-for=amount]').classList.contains('bad')")), "bad amount is flagged");
  await fill('[name="amount"]', "1.5");
  expect(!(await evaluate("document.querySelector('#out').hidden")), "a transparent recipient is valid ZIP 321 by default");
  await evaluate("document.querySelector('#shielded-only').click()");
  expect((await evaluate("document.querySelector('.hint[data-for=address]').textContent")).includes("Shielded only: this is a transparent address"), "shielded-only flags a t-address");
  expect(await evaluate("document.querySelector('#out').hidden"), "shielded-only: no link for a transparent recipient");
  await evaluate("document.querySelector('#shielded-only').click()");
  await evaluate("document.querySelector('#add').click()");
  await fill('[name="address"]', ZS, 1);
  await fill('[name="amount"]', "2", 1);
  await evaluate("document.querySelector('#network').value='main'; document.querySelector('#network').dispatchEvent(new Event('change'))");
  expect((await evaluate("document.querySelectorAll('.hint[data-for=address]')[1].textContent")).includes("different network"), "testnet address rejected when mainnet is selected");
  await evaluate("document.querySelector('#network').value=''; document.querySelector('#network').dispatchEvent(new Event('change'))");
  expect((await evaluate("document.querySelector('#out-error').textContent")).includes("mixes mainnet and testnet"), "mixed networks explained");

  await evaluate("document.querySelector('[data-lang=ru]').click()");
  expect((await evaluate("document.querySelector('#out-error').textContent")).includes("смешаны"), "Russian explanation");
  await evaluate("document.querySelector('[data-lang=kk]').click()");
  expect((await evaluate("document.querySelector('#out-error').textContent")).includes("араласқан"), "Kazakh explanation");
  expect((await evaluate("document.querySelector('.privacy h2').textContent")) === "Кім не көреді", "Kazakh privacy note");

  await evaluate("document.querySelector('#tab-check').click()");
  expect(await evaluate("getComputedStyle(document.querySelector('#panel-create')).display === 'none'"), "create panel is hidden on the check tab");
  await evaluate("document.querySelector('#examples button').click()");
  expect((await evaluate("document.querySelector('#check-out').textContent")).includes("ZIP 321"), "valid example is accepted");
  expect((await evaluate("document.querySelector('#check-out').textContent")).includes("123.456"), "amounts are shown");
  await shot("check-valid-kk.png");
  await evaluate("document.querySelector('[data-lang=en]').click()");
  await evaluate("document.querySelector('#shielded-only').click()");
  let sh = await evaluate("document.querySelector('#check-out').textContent");
  expect(sh.includes("Not fully shielded") && sh.includes("Payment 1: Shielded only") && !sh.includes("Payment 2: Shielded"), "shielded-only flags the transparent payment in a checked link");
  await evaluate("document.querySelector('#shielded-only').click()");
  expect(!(await evaluate("document.querySelector('#check-out').textContent")).includes("Not fully shielded"), "shielded-only off: no flag");
  await evaluate("document.querySelectorAll('#examples button')[2].click()");
  const txt = await evaluate("document.querySelector('#check-out').textContent");
  expect(txt.includes("Invalid link") && txt.includes("base64url") && txt.includes("memo"), "padded memo explained");
  await shot("check-invalid-en.png");
  // text safety: a look-alike label (Cyrillic "с"), a bidi override and an address inside the message
  const setCheck = (u) => evaluate(`(() => { const i = document.querySelector('#check-input'); i.value = ${JSON.stringify(u)}; i.dispatchEvent(new Event('input')); })()`);
  await setCheck("zcash:" + ZS + "?amount=1&label=Z%D1%81ash%20Shop&message=pay%20%E2%80%AEfirst%20then%20send%20to%20t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC");
  let tw = await evaluate("document.querySelector('#check-out').textContent");
  expect(tw.includes("Valid ZIP 321 link") && tw.includes("Text warnings") && tw.includes("mixes alphabets") && tw.includes("bidirectional") && tw.includes("phishing"), "text warnings on the check tab");
  await evaluate("document.querySelector('[data-lang=ru]').click()");
  expect((await evaluate("document.querySelector('#check-out').textContent")).includes("смешаны алфавиты"), "text warnings in Russian");
  await evaluate("document.querySelector('[data-lang=kk]').click()");
  expect((await evaluate("document.querySelector('#check-out').textContent")).includes("әліпбилер араласқан"), "text warnings in Kazakh");
  await evaluate("document.querySelector('[data-lang=en]').click()");
  await shot("check-text-warnings-en.png");
  // require Orchard: the Sapling address passes shielded-only but has no Orchard receiver
  await setCheck("zcash:" + ZS + "?amount=1");
  await evaluate("document.querySelector('#require-orchard').click()");
  tw = await evaluate("document.querySelector('#check-out').textContent");
  expect(tw.includes("No Orchard receiver") && tw.includes("Payment 1: Require Orchard") && !tw.includes("Text warnings"), "require-orchard flags a Sapling address");
  await evaluate("document.querySelector('#require-orchard').click()");
  expect(!(await evaluate("document.querySelector('#check-out').textContent")).includes("No Orchard receiver"), "require-orchard off: no flag");

  await evaluate("document.querySelector('#tab-invoice').click()");
  expect(await evaluate("getComputedStyle(document.querySelector('#panel-check')).display === 'none'"), "check panel is hidden on the invoice tab");
  await evaluate("document.querySelector('#ex-extra').click()");
  let inv = await evaluate("document.querySelector('#inv-out').textContent");
  expect(inv.includes("does not match") && inv.includes("not on the invoice: 0.1 ZEC") && inv.includes("total alone"), "extra recipient with the same total is caught");
  expect(await evaluate("document.querySelectorAll('#inv-out tr.st-extra').length === 1"), "the extra recipient has its own table row");
  await evaluate("document.querySelector('#ex-moved').click()");
  inv = await evaluate("document.querySelector('#inv-out').textContent");
  expect(inv.includes("the invoice asks 1 ZEC") && inv.includes("the link asks 2 ZEC"), "amount moved between recipients is caught");
  await evaluate("document.querySelector('#ex-ua').click()");
  inv = await evaluate("document.querySelector('#inv-out').textContent");
  expect(inv.includes("share a sapling receiver") && inv.includes("byte-for-byte"), "look-alike Unified Address is explained");
  await evaluate("document.querySelector('#ex-zero').click()");
  inv = await evaluate("document.querySelector('#inv-out').textContent");
  expect(inv.includes("misplaced decimal point: 0.012 ZEC instead of 0.0012 ZEC, 10× more"), "missing zero is reported as a misplaced decimal point");
  expect(await evaluate("document.querySelectorAll('#inv-out li.note').length === 1"), "the decimal-shift finding is shown as a note");
  await evaluate("document.querySelector('[data-lang=ru]').click()");
  expect((await evaluate("document.querySelector('#inv-out').textContent")).includes("в 10 раз больше"), "missing zero in Russian");
  await evaluate("document.querySelector('[data-lang=kk]').click()");
  expect((await evaluate("document.querySelector('#inv-out').textContent")).includes("10 есе көп"), "missing zero in Kazakh");
  await evaluate("document.querySelector('[data-lang=en]').click()");
  await shot("invoice-missing-zero-en.png");
  await evaluate("(() => { const u = document.querySelector('#inv-uri'); u.value = 'zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1'; u.dispatchEvent(new Event('input')); })()");
  await evaluate("(() => { const j = document.querySelector('#inv-json'); j.value = JSON.stringify({network: 'test', payments: [{address: 'tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU', amount: '1'}]}); j.dispatchEvent(new Event('input')); })()");
  expect((await evaluate("document.querySelector('#inv-out').textContent")).includes("matches the invoice"), "a matching link is accepted");
  // saved addresses: a link address that only looks like one of them is address poisoning
  await evaluate("(() => { const u = document.querySelector('#inv-uri'); u.value = 'zcash:?address=utest1zks8l777ym5xppxuwxgun6wu0pqa77458ucsszkjd75atr0ur0ddgjc7l8yxu783sxnur4a0hukzgjcak667x69pnxkn9a8v3q898hze&amount=0.04&address.1=ztestsapling1z22plj8fatn4qc3xdr4dfmkaxaf6qgv0z79kvwspxkr75pl99kqutucpu2f9rqdf0uxhz52yeg9&amount.1=0.01'; u.dispatchEvent(new Event('input')); })()");
  await evaluate("(() => { const j = document.querySelector('#inv-json'); j.value = JSON.stringify({payments: [{address: 'utest1zks8l777ym5xppxuwxgun6wu0pqa77458ucsszkjd75atr0ur0ddgjc7l8yxu783sxnur4a0hukzgjcak667x69pnxkn9a8v3q898hze', amount: '0.05'}]}); j.dispatchEvent(new Event('input')); })()");
  expect(!(await evaluate("document.querySelector('#inv-out').textContent")).includes("address poisoning"), "no lookalike without saved addresses");
  await evaluate("(() => { const k = document.querySelector('#inv-known'); k.value = 'ztestsapling1z22pljrqeudfpzujkf8a8t4nv282m5alfuhylq5xhx862j69guscckmddarqpkmz63ktqxpyeg9'; k.dispatchEvent(new Event('input')); })()");
  expect((await evaluate("document.querySelector('#inv-out').textContent")).includes("looks like your saved address ztestsapling1z22pljrqeudfpzujkf8a8t4nv282m5alfuhylq5xhx862j69guscckmddarqpkmz63ktqxpyeg9"), "a lookalike of a saved address is named");
  await evaluate("(() => { const k = document.querySelector('#inv-known'); k.value = ''; k.dispatchEvent(new Event('input')); })()");
  await evaluate("(() => { const j = document.querySelector('#inv-json'); j.value = '[{\"address\": \"tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU\", \"amount\": 1}]'; j.dispatchEvent(new Event('input')); })()");
  expect((await evaluate("document.querySelector('#inv-out').textContent")).includes("cannot be used"), "a float amount in the invoice is refused");
  await evaluate("document.querySelector('[data-lang=ru]').click(); document.querySelector('#ex-extra').click()");
  expect((await evaluate("document.querySelector('#inv-out').textContent")).includes("Ссылка добавляет получателя"), "invoice findings in Russian");
  await evaluate("document.querySelector('[data-lang=kk]').click()");
  expect((await evaluate("document.querySelector('#inv-out').textContent")).includes("шотта жоқ алушыны"), "invoice findings in Kazakh");
  await evaluate("document.querySelector('[data-lang=en]').click(); document.querySelector('#ex-extra').click()");
  await shot("invoice-extra-en.png");

  expect(consoleErrors.length === 0, "no console errors or network requests: " + consoleErrors.join(" | "));
  ws.close();
  proc.kill();
  process.exit(failures.length ? 1 : 0);
})().catch((e) => { console.error(e); proc.kill(); process.exit(2); });
