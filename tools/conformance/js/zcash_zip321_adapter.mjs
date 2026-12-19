// Conformance adapter for the npm package `zcash-zip321` (0.1.1).
//   cd tools/conformance/js && npm install --ignore-scripts
//   python -m zip321 conformance --include-placeholders -- node tools/conformance/js/zcash_zip321_adapter.mjs
import { parsePaymentRequest, ZIP321Error } from "zcash-zip321";

const hex = (b) => Buffer.from(b).toString("hex");
const chunks = [];
process.stdin.on("data", (c) => chunks.push(c));
process.stdin.on("end", () => {
  const uri = Buffer.concat(chunks).toString("utf8").replace(/[\r\n]+$/, "");
  const options = { validateAddresses: process.env.ZIP321_SKIP_ADDRESS_CHECK !== "1" };
  if (process.env.ZIP321_NETWORK) options.network = process.env.ZIP321_NETWORK;
  let out;
  try {
    const req = parsePaymentRequest(uri, options);
    out = {
      ok: true,
      payments: req.payments.map((p) => ({
        index: p.index,
        address: p.address,
        amount_zat: p.amount === undefined ? null : p.amount.toString(),
        memo_hex: p.memo === undefined ? null : hex(p.memo),
        label: p.label ?? null,
        message: p.message ?? null,
      })),
    };
  } catch (e) {
    if (!(e instanceof ZIP321Error)) {
      out = { ok: false, error: "CRASH", detail: String(e && e.stack || e) };
    } else {
      out = { ok: false, error: e.code, detail: e.message };
    }
  }
  process.stdout.write(JSON.stringify(out) + "\n");
});
