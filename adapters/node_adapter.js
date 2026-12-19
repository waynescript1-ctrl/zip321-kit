// Conformance adapter for web/zip321.js (the parser used by the web page).
//   python -m zip321 conformance -- node adapters/node_adapter.js
const path = require("path");
const Z = require(path.join(__dirname, "..", "web", "zip321.js"));

const chunks = [];
process.stdin.on("data", (c) => chunks.push(c));
process.stdin.on("end", () => {
  const uri = Buffer.concat(chunks).toString("utf8").replace(/[\r\n]+$/, "");
  let out;
  try {
    const req = Z.parse(uri, {
      network: process.env.ZIP321_NETWORK || null,
      checkAddresses: process.env.ZIP321_SKIP_ADDRESS_CHECK !== "1",
    });
    out = Z.toJSON(req);
  } catch (e) {
    if (!(e instanceof Z.Zip321Error)) throw e;
    out = { ok: false, error: e.code, param: e.param, detail: e.detail };
  }
  process.stdout.write(JSON.stringify(out) + "\n");
});
