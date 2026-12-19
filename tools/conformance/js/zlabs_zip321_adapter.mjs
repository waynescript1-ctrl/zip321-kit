// Conformance adapter for the npm package `@z-labs/zip321` (0.1.1).
//   cd tools/conformance/js && npm install --ignore-scripts
//   python -m zip321 conformance --include-placeholders -- node tools/conformance/js/zlabs_zip321_adapter.mjs
// The package does not validate addresses or networks; it parses the URI grammar only.
import { parsePaymentUri, base64UrlDecode } from "@z-labs/zip321";

const hex = (b) => Buffer.from(b).toString("hex");
const chunks = [];
process.stdin.on("data", (c) => chunks.push(c));
process.stdin.on("end", () => {
  const uri = Buffer.concat(chunks).toString("utf8").replace(/[\r\n]+$/, "");
  let out;
  try {
    const req = parsePaymentUri(uri);
    out = {
      ok: true,
      payments: req.payments.map((p) => ({
        index: p.index,
        address: p.address ?? null,
        amount_zat: p.amountZats === undefined ? null : p.amountZats.toString(),
        memo_hex: p.memo === undefined ? null : hex(base64UrlDecode(p.memo)),
        label: p.label ?? null,
        message: p.message ?? null,
      })),
    };
  } catch (e) {
    out = { ok: false, error: e && e.name === "Error" ? "ERROR" : String(e && e.name), detail: String(e && e.message) };
  }
  process.stdout.write(JSON.stringify(out) + "\n");
});
