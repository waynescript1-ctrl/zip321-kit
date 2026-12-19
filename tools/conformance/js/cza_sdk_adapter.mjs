// Conformance adapter for create-zcash-app's TypeScript SDK, `@zcash-app/sdk` 0.1.0-alpha.12 (Apache-2.0):
// its `parsePaymentRequest` (dist/payment.js), the ZIP 321 reader a scaffolded app gets.
//   cd tools/conformance/js && npm install --ignore-scripts
//   python -m zip321 conformance --include-placeholders -- node tools/conformance/js/cza_sdk_adapter.mjs
// Only payment.js is loaded (it needs nothing else; the SDK's index pulls in gRPC and the native core).
// The function returns one payment {to, value?, memo?, label?}; it has no message field, so message is not
// printed and not compared. Its memo is decoded to a UTF-8 string, printed here as the hex of that string.
import { createRequire } from "module";

const require = createRequire(import.meta.url);
const { parsePaymentRequest } = require("@zcash-app/sdk/dist/payment.js");

const chunks = [];
process.stdin.on("data", (c) => chunks.push(c));
process.stdin.on("end", () => {
  const uri = Buffer.concat(chunks).toString("utf8").replace(/[\r\n]+$/, "");
  let out;
  try {
    const r = parsePaymentRequest(uri);
    out = {
      ok: true,
      payments: [{
        index: 0,
        address: r.to,
        amount_zat: r.value === undefined ? null : r.value.toString(),
        memo_hex: r.memo === undefined ? null : Buffer.from(r.memo, "utf8").toString("hex"),
        label: r.label ?? null,
      }],
    };
  } catch (e) {
    out = { ok: false, error: e && e.code ? String(e.code) : "THROWN", detail: String(e && e.message || e) };
  }
  process.stdout.write(JSON.stringify(out) + "\n");
});
