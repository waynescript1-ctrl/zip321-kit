// Headless end-to-end check of the built extension (dist/extension).
// Usage: node tools/extension_check.js <chromium-chrome-or-edge-exe>
//
// Loads the unpacked extension through the DevTools protocol over a pipe
// (Extensions.loadUnpacked; works in Chromium, Chrome and Edge, which ignore
// --load-extension), serves tests/data/extension-page.html from 127.0.0.1 and
// asserts on the badges, the tooltips, the popup and the context menu handler.
//
// The copy under test differs from dist/extension in one line of the manifest:
// "<all_urls>" is moved from optional_host_permissions to host_permissions. A
// headless browser cannot click the permission prompt, so this stands for the
// user having switched on "Mark links on every page". Exits non-zero on any
// failure, page error or request that leaves 127.0.0.1.
"use strict";
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const os = require("os");
const path = require("path");

const exe = process.argv[2];
const ROOT = path.resolve(__dirname, "..");
const DIST = path.join(ROOT, "dist", "extension");
const E = require(path.join(DIST, "lint.js"));
const PAGE = fs.readFileSync(path.join(ROOT, "tests", "data", "extension-page.html"), "utf8");

const failures = [];
function expect(cond, msg) { if (!cond) failures.push(msg); console.log((cond ? "ok   " : "FAIL ") + msg); }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------------------------------------------------------------- extension copy with the permission granted
const ext = fs.mkdtempSync(path.join(os.tmpdir(), "zip321-ext-"));
for (const f of fs.readdirSync(DIST)) fs.copyFileSync(path.join(DIST, f), path.join(ext, f));
const manifest = JSON.parse(fs.readFileSync(path.join(ext, "manifest.json"), "utf8"));
manifest.host_permissions = manifest.optional_host_permissions;
delete manifest.optional_host_permissions;
fs.writeFileSync(path.join(ext, "manifest.json"), JSON.stringify(manifest, null, 2));

// ---------------------------------------------------------------- local page
const extra = `<script>setTimeout(() => { const a = document.createElement("a"); a.id = "late"; a.dataset.expect = "bad";
  a.dataset.code = "PERCENT_NOT_ALLOWED"; a.href = document.getElementById("pct-amount").getAttribute("href");
  a.textContent = "added later"; document.body.append(a); }, 2500);</script>`;
const server = http.createServer((req, res) => {
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  res.end(req.url.startsWith("/dynamic") ? PAGE.replace("</body>", extra + "\n</body>") : PAGE);
});

// ---------------------------------------------------------------- CDP over a pipe
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "zip321-ext-profile-"));
const proc = spawn(exe, ["--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
  "--remote-debugging-pipe", "--enable-unsafe-extension-debugging", `--user-data-dir=${profile}`,
  ...(process.env.CI ? ["--no-sandbox"] : []), "about:blank"], { stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"] });
const out = proc.stdio[3], inp = proc.stdio[4];
let id = 0, buf = "";
const pending = new Map();
const problems = [];
const handlers = [];
inp.on("data", (chunk) => {
  buf += chunk.toString("utf8");
  let i;
  while ((i = buf.indexOf("\0")) >= 0) {
    const m = JSON.parse(buf.slice(0, i));
    buf = buf.slice(i + 1);
    if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.reject(new Error(m.error.message)) : p.resolve(m.result); }
    else handlers.forEach((h) => h(m));
  }
});
function send(method, params, sessionId) {
  return new Promise((resolve, reject) => {
    const i = ++id;
    pending.set(i, { resolve, reject });
    out.write(JSON.stringify(Object.assign({ id: i, method, params: params || {} }, sessionId ? { sessionId } : {})) + "\0");
  });
}
handlers.push((m) => {
  if (m.method === "Runtime.exceptionThrown") problems.push("exception: " + JSON.stringify(m.params.exceptionDetails).slice(0, 300));
  if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") problems.push("console error: " + JSON.stringify(m.params.args).slice(0, 300));
  if (m.method === "Network.requestWillBeSent") {
    const u = m.params.request.url;
    if (!/^(chrome-extension|data|blob):/.test(u) && !u.startsWith("http://127.0.0.1:")) problems.push("network request: " + u);
  }
});
async function evaluate(sessionId, expr) {
  const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }, sessionId);
  if (r.exceptionDetails) throw new Error("exception: " + JSON.stringify(r.exceptionDetails).slice(0, 400));
  return r.result.value;
}
async function open(url) {
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  await send("Runtime.enable", {}, sessionId);
  await send("Network.enable", {}, sessionId);
  await send("Page.enable", {}, sessionId);
  await send("Page.navigate", { url }, sessionId);
  await sleep(1200);
  return { targetId, sessionId };
}
async function waitFor(sessionId, expr, ms) {
  for (let t = 0; t < (ms || 8000); t += 200) {
    if (await evaluate(sessionId, expr)) return true;
    await sleep(200);
  }
  return false;
}
const BADGES = `[...document.querySelectorAll('a[id]')].map((a) => ({ id: a.id, expect: a.dataset.expect || null,
  code: a.dataset.code || null, status: a.getAttribute('data-zip321-status'),
  title: a.nextElementSibling && a.nextElementSibling.hasAttribute('data-zip321-badge') ? a.nextElementSibling.getAttribute('title') : null }))`;
// The text of a message up to its first placeholder: enough to know the right reason is shown.
const stem = (code, lang) => E.message({ code, values: {} }, lang).split("{")[0].slice(0, 40);

(async () => {
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const { id: extId } = await send("Extensions.loadUnpacked", { path: ext });
  expect(/^[a-p]{32}$/.test(extId), "extension loads unpacked: " + extId);

  let sw = null;
  for (let i = 0; i < 50 && !sw; i++) {
    const { targetInfos } = await send("Target.getTargets");
    sw = targetInfos.find((t) => t.type === "service_worker" && t.url.startsWith(`chrome-extension://${extId}/`));
    if (!sw) await sleep(200);
  }
  expect(!!sw, "service worker starts");
  const { sessionId: swS } = await send("Target.attachToTarget", { targetId: sw.targetId, flatten: true });
  await send("Runtime.enable", {}, swS);
  await evaluate(swS, "chrome.storage.local.set({ lang: 'en', network: 'main' })");
  expect(await evaluate(swS, "syncAuto()"), "every-page mode is on once the host permission is granted");
  const registered = await evaluate(swS, "chrome.scripting.getRegisteredContentScripts().then((s) => s.map((x) => x.id + ':' + x.js.join(',')))");
  expect(registered.length === 1 && registered[0].includes("zip321.js") && registered[0].endsWith("content.js"), "content script registered: " + registered);

  // 1. badges appear on their own (every-page mode), one per zcash: link, none on other links
  const page = await open(base + "/dynamic");
  expect(await waitFor(page.sessionId, "document.querySelectorAll('[data-zip321-badge]').length >= 10"), "badges appear without a click");
  let rows = await evaluate(page.sessionId, BADGES);
  for (const r of rows.filter((x) => x.expect)) {
    expect(r.status === r.expect, `${r.id}: badge ${r.status}, expected ${r.expect}`);
    if (r.code) expect(r.title && r.title.includes(stem(r.code, "en")), `${r.id}: tooltip explains ${r.code}`);
  }
  expect(rows.find((x) => x.id === "web").status === null, "a https link gets no badge");
  expect(await waitFor(page.sessionId, "document.getElementById('late') && document.getElementById('late').getAttribute('data-zip321-status') === 'bad'"),
    "a link added later is marked too");
  const good = rows.find((x) => x.id === "good");
  expect(good.title.startsWith("ZIP 321 check: OK"), "OK tooltip: " + JSON.stringify(good.title));

  // 2. language follows the setting: Kazakh, then Russian
  await evaluate(swS, "chrome.storage.local.set({ lang: 'kk' })");
  expect(await waitFor(page.sessionId, `(${BADGES}).find((x) => x.id === 'shift').title.includes(${JSON.stringify(stem("AMOUNT_TEXT_SHIFT", "kk"))})`), "tooltips switch to Kazakh");
  await evaluate(swS, "chrome.storage.local.set({ lang: 'ru' })");
  expect(await waitFor(page.sessionId, `(${BADGES}).find((x) => x.id === 'testnet').title.includes(${JSON.stringify(stem("NETWORK_MISMATCH", "ru"))})`), "tooltips switch to Russian");
  // network setting: Testnet makes the testnet link OK and the mainnet ones BAD
  await evaluate(swS, "chrome.storage.local.set({ lang: 'en', network: 'test' })");
  expect(await waitFor(page.sessionId, `(${BADGES}).find((x) => x.id === 'testnet').status === 'ok' && (${BADGES}).find((x) => x.id === 'good').status === 'bad'`),
    "network setting is applied to the badges");
  await evaluate(swS, "chrome.storage.local.set({ network: 'main' })");
  await waitFor(page.sessionId, `(${BADGES}).find((x) => x.id === 'good').status === 'ok'`);

  // 3. marking on demand (toolbar button / page menu): the same scanner, a summary comes back
  const counts = await evaluate(swS, "chrome.tabs.query({ url: 'http://127.0.0.1/*' }).then((t) => scanTab(t[0].id))");
  expect(counts && counts.n === 11 && counts.ok === 2 && counts.warn === 4 && counts.bad === 5, "scan on demand counts the links: " + JSON.stringify(counts));
  expect(await evaluate(page.sessionId, "document.querySelectorAll('[data-zip321-badge]').length") === 11, "scanning again adds no second badge");

  // 4. the page cannot see the checker (isolated world)
  expect(await evaluate(page.sessionId, "typeof Zip321Ext === 'undefined' && typeof Zip321 === 'undefined'"), "nothing is added to the page's own scripts");

  // 5. popup with a link: fields, findings, QR
  const memoHref = await evaluate(page.sessionId, "document.getElementById('memo-addr').getAttribute('href')");
  const pop = await open(`chrome-extension://${extId}/popup.html?lang=en&uri=` + encodeURIComponent(memoHref));
  const view = await evaluate(pop.sessionId, `({ status: document.getElementById('verdict').dataset.status,
    fields: [...document.querySelectorAll('table.fields tr')].map((r) => r.textContent),
    codes: [...document.querySelectorAll('#findings li')].map((li) => li.dataset.code),
    qr: document.querySelector('#qr svg') ? +document.querySelector('#qr svg').dataset.modules : 0,
    scanHidden: document.getElementById('scan').hidden })`);
  expect(view.status === "warn", "popup verdict WARN for an address inside the memo");
  expect(view.fields.some((f) => f.startsWith("Memo") && f.includes("Refund? Send to t1Hxw6")), "popup decodes the memo: " + view.fields.join(" | "));
  expect(view.fields.some((f) => f.startsWith("Amount") && f.includes("1 ZEC")), "popup shows the amount");
  expect(view.codes.includes("TEXT_EMBEDDED_ADDRESS") && view.codes.includes("MEMO_IS_PUBLIC"), "popup lists the findings: " + view.codes);
  expect(view.qr >= 21, "popup draws a QR code (" + view.qr + " modules)");
  expect(view.scanHidden, "the check window has no scan button");

  // 6. popup: paste a link and an invoice, the decimal-shift finding
  const inv = JSON.stringify({ network: "main", payments: [{ address: "zs19q5j52ev95hz7vp3xgengdfkxuurjw3m8s7nu06qg9pyx3z9ger5sj22fdxy6nj02pg4yqp0h83", amount: "1.5" }] });
  const p2 = await open(`chrome-extension://${extId}/popup.html?lang=ru`);
  const cmp = await evaluate(p2.sessionId, `(() => {
    const set = (id, v) => { const n = document.getElementById(id); n.value = v; n.dispatchEvent(new Event('input')); };
    set('invoice', ${JSON.stringify(inv)});
    set('link', 'Pay here: ' + ${JSON.stringify("zcash:zs19q5j52ev95hz7vp3xgengdfkxuurjw3m8s7nu06qg9pyx3z9ger5sj22fdxy6nj02pg4yqp0h83?amount=15")} + ' thanks');
    document.getElementById('check').click();
    return { status: document.getElementById('verdict').dataset.status,
      codes: [...document.querySelectorAll('#inv-out li')].map((li) => li.dataset.code),
      text: document.getElementById('inv-out').textContent, title: document.querySelector('h1').textContent };
  })()`);
  expect(cmp.status === "ok", "the link alone is valid");
  expect(cmp.codes.includes("AMOUNT_DIFFERS") && cmp.codes.includes("AMOUNT_DECIMAL_SHIFT"), "invoice compare finds the misplaced decimal point: " + cmp.codes);
  expect(cmp.text.includes("запятая не на месте") && cmp.title === "Проверка ZIP 321", "popup speaks Russian");
  const pct = await evaluate(p2.sessionId, `(() => { const n = document.getElementById('link'); n.value = ${JSON.stringify("zcash:zs19q5j52ev95hz7vp3xgengdfkxuurjw3m8s7nu06qg9pyx3z9ger5sj22fdxy6nj02pg4yqp0h83?amount=1%2E5")};
    document.getElementById('invoice').value = ''; document.getElementById('check').click();
    return { status: document.getElementById('verdict').dataset.status, codes: [...document.querySelectorAll('#findings li')].map((li) => li.dataset.code) }; })()`);
  expect(pct.status === "bad" && pct.codes[0] === "PERCENT_NOT_ALLOWED", "percent-encoded amount is BAD in the popup");

  // 7. context menu: "Check ZIP 321 link" on a link and on selected text opens the check window
  await evaluate(swS, `onMenu({ menuItemId: 'zip321-check', linkUrl: ${JSON.stringify("zcash:t1Hxw6JqWMnhDK5jRCieg5bFHM2qt7UtQvu?amount=2")} }, null)`);
  await evaluate(swS, `onMenu({ menuItemId: 'zip321-check', selectionText: 'send zcash:t1Hxw6JqWMnhDK5jRCieg5bFHM2qt7UtQvu?amount=3 now' }, null)`);
  await sleep(800);
  const { targetInfos } = await send("Target.getTargets");
  const windows = targetInfos.filter((t) => t.url.startsWith(`chrome-extension://${extId}/popup.html?uri=`)).map((t) => decodeURIComponent(t.url.split("uri=")[1]));
  expect(windows.includes("zcash:t1Hxw6JqWMnhDK5jRCieg5bFHM2qt7UtQvu?amount=2"), "menu on a link opens the check window");
  expect(windows.includes("zcash:t1Hxw6JqWMnhDK5jRCieg5bFHM2qt7UtQvu?amount=3"), "menu on selected text finds the link in it");
  const menus = await evaluate(swS, "new Promise((r) => chrome.contextMenus.update('zip321-check', {}, () => r(!chrome.runtime.lastError)))");
  expect(menus, "context menu item exists");

  expect(problems.length === 0, "no page errors and no requests outside 127.0.0.1" + (problems.length ? ": " + problems.join("; ") : ""));
})().catch((e) => { failures.push(String(e && e.stack || e)); console.log("FAIL " + (e && e.stack || e)); }).finally(async () => {
  try { await send("Browser.close"); } catch (e) { /* already gone */ }
  proc.kill();
  server.close();
  console.log(failures.length ? `${failures.length} FAIL` : "0 FAIL");
  setTimeout(() => process.exit(failures.length ? 1 : 0), 300);
});
