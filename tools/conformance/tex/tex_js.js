// The same reading of cryppit's TEX vectors as run_tex.py, done by web/zip321.js (the web page's parser).
//   node tools/conformance/tex/tex_js.js   -> one JSON array, one record per case, in file order
// run_tex.py --js compares these records with the vectors.
const fs = require("fs");
const path = require("path");
const Z = require(path.join(__dirname, "..", "..", "..", "web", "zip321.js"));
const I = Z._internal;
const T_PREFIX = { main: "1cb8", test: "1d25" };
const TEX_HRP = { main: "tex", test: "textest" };

function ours(c) {
  const inp = c.input, net = c.consumer_network;
  try {
    if (c.direction === "payment_request") {
      const req = Z.parse(inp, { network: net });
      return { valid: true, recipients: req.payments.map((p, i) => ({
        index: i, address: p.address, tex: /^(tex1|textest1)/i.test(p.address), memo: p.memo !== null })) };
    }
    const info = Z.decodeAddress(inp);
    if (c.direction === "decode") {
      if (info.kind !== "tex") return { valid: false, error: "not a TEX address (" + info.kind + ")" };
      if (info.network !== net) return { valid: false, error: "wrong-network" };
      const h = I.hex(I.bech32Decode(inp)[1]);
      return { valid: true, network: info.network, pubkey_hash: h,
        transparent: I.base58checkEncode(I.fromHex(T_PREFIX[info.network] + h)),
        script_pubkey: "76a914" + h + "88ac" };
    }
    if (info.kind !== "p2pkh") return { valid: false, error: info.kind === "p2sh" ? "not-p2pkh" : "not transparent (" + info.kind + ")" };
    if (info.network !== net) return { valid: false, error: "wrong-network" };
    const h = I.base58checkDecode(inp).subarray(2);
    return { valid: true, network: info.network, tex: I.bech32Encode(TEX_HRP[info.network], h, "bech32m"), pubkey_hash: I.hex(h) };
  } catch (e) {
    return { valid: false, error: e.code || e.name || String(e) };
  }
}

const data = JSON.parse(fs.readFileSync(path.join(__dirname, "tex-vectors.json"), "utf8"));
process.stdout.write(JSON.stringify(data.cases.map(ours)) + "\n");
