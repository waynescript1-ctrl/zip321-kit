// Screenshots of web/index.html for the README: three screens, desktop and phone.
// Usage: node --experimental-websocket tools/screenshots.js <chrome-or-edge-exe> [out-dir, default docs/screens]
// Headless (no window). Desktop: 1366x900. Phone: 390x844 at 2x, touch, mobile viewport.
// The page is opened from disk; any non-file request or console error fails the run.
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const exe = process.argv[2];
const out = path.resolve(process.argv[3] || path.join(__dirname, "..", "docs", "screens"));
const page = "file:///" + path.resolve(__dirname, "..", "web", "index.html").replace(/\\/g, "/");
const port = 9800 + Math.floor(Math.random() * 150);
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "zip321-shots-"));
const proc = spawn(exe, ["--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
  "--hide-scrollbars", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  ...(process.env.CI ? ["--no-sandbox"] : []), "about:blank"], { stdio: "ignore" });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const errors = [];
let ws, id = 0;
const pending = new Map();
const send = (method, params) => new Promise((resolve, reject) => {
  const i = ++id; pending.set(i, { resolve, reject });
  ws.send(JSON.stringify({ id: i, method, params: params || {} }));
});
async function evaluate(expr) {
  const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error("page exception: " + JSON.stringify(r.exceptionDetails).slice(0, 300));
  return r.result.value;
}
const fill = (sel, v) => evaluate(`(() => { const n = document.querySelector('#recipients .recipient ${sel}');
  n.value = ${JSON.stringify(v)}; n.dispatchEvent(new Event('input', { bubbles: true })); })()`);

const DEVICES = {
  desktop: { width: 1366, height: 900, deviceScaleFactor: 1, mobile: false },
  phone: { width: 390, height: 844, deviceScaleFactor: 2, mobile: true },
};
const ZS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez";
// [file name, steps, element to bring into view, text the screen must show]
const SCENES = [
  ["create", async () => {
    await fill('[name="address"]', ZS); await fill('[name="amount"]', "0.1");
    await fill('[name="memo"]', "Order 42"); await fill('[name="label"]', "Coffee shop");
  }, "#out", "zcash:ztestsapling1"],
  ["check-dangerous", async () => {
    await evaluate("document.querySelector('#tab-check').click()");
    await evaluate("document.querySelector('#danger').click()");
  }, "#check-out", "PERCENT_NOT_ALLOWED"],
  ["invoice", async () => {
    await evaluate("document.querySelector('#tab-invoice').click()");
    await evaluate("document.querySelector('#ex-zero').click()");
  }, "#inv-out", "10"],
];

(async () => {
  fs.mkdirSync(out, { recursive: true });
  let targets;
  for (let i = 0; i < 50; i++) {
    try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (targets.length) break; } catch (e) { /* not up */ }
    await sleep(200);
  }
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r));
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.reject(new Error(m.error.message)) : p.resolve(m.result); }
    if (m.method === "Runtime.exceptionThrown") errors.push(JSON.stringify(m.params.exceptionDetails).slice(0, 300));
    if (m.method === "Network.requestWillBeSent" && !/^(file|data|blob):/.test(m.params.request.url)) errors.push("network request: " + m.params.request.url);
  });
  await send("Runtime.enable"); await send("Page.enable"); await send("Network.enable");
  const made = [];
  for (const [dev, metrics] of Object.entries(DEVICES)) {
    await send("Emulation.setDeviceMetricsOverride", metrics);
    await send("Emulation.setTouchEmulationEnabled", { enabled: metrics.mobile });
    for (const [name, steps, focus, mustShow] of SCENES) {
      await send("Page.navigate", { url: page });
      await sleep(900);
      await evaluate("document.querySelector('[data-lang=en]').click()");
      await steps();
      await sleep(300);
      const text = await evaluate(`document.querySelector(${JSON.stringify(focus)}).textContent`);
      if (!text.includes(mustShow)) errors.push(`${dev}/${name}: ${focus} does not show ${mustShow}`);
      // desktop: the top of the page (tabs, form and result side by side); phone: the result in view
      await evaluate(dev === "phone"
        ? `document.querySelector(${JSON.stringify(focus)}).scrollIntoView({ block: 'start' }); window.scrollBy(0, -120)`
        : "window.scrollTo(0, 0)");
      await sleep(200);
      const r = await send("Page.captureScreenshot", { format: "png" });
      const file = path.join(out, `${name}-${dev}.png`);
      fs.writeFileSync(file, Buffer.from(r.data, "base64"));
      made.push(path.relative(process.cwd(), file));
    }
  }
  made.forEach((f) => console.log("wrote " + f));
  errors.forEach((e) => console.log("FAIL " + e));
  ws.close(); proc.kill();
  process.exit(errors.length ? 1 : 0);
})().catch((e) => { console.error(e); proc.kill(); process.exit(1); });
