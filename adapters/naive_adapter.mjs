// A ZIP 321 parser written the quick way, on top of URLSearchParams, wrapped as
// a conformance adapter. It is here to show two things:
//   1. how small an adapter is: read one URI on stdin, print one JSON line;
//   2. what the vectors catch in code that looks fine at first sight.
//
//   python -m zip321 conformance -- node adapters/naive_adapter.mjs
//
// To test your own parser, replace naiveParse() with a call to it.

function naiveParse(uri) {
  if (!uri.startsWith("zcash:")) throw new Error("not a zcash: URI");
  const [path, query = ""] = uri.slice(6).split("?");
  const byIndex = new Map();
  const get = (i) => byIndex.get(i) ?? byIndex.set(i, { index: i }).get(i);
  if (path) get(0).address = path;
  for (const [key, value] of new URLSearchParams(query)) {
    const [name, idx] = key.split(".");
    const p = get(idx ? Number(idx) : 0);
    if (name === "address") p.address = value;
    else if (name === "amount") p.amount_zat = String(Math.round(parseFloat(value) * 1e8));
    else if (name === "memo") p.memo_hex = Buffer.from(value, "base64url").toString("hex");
    else if (name === "label" || name === "message") p[name] = value;
    else if (name.startsWith("req-")) throw new Error("unknown required parameter " + name);
  }
  const payments = [...byIndex.values()].sort((a, b) => a.index - b.index);
  if (!payments.length || payments.some((p) => !p.address)) throw new Error("missing address");
  return payments;
}

const chunks = [];
process.stdin.on("data", (c) => chunks.push(c));
process.stdin.on("end", () => {
  const uri = Buffer.concat(chunks).toString("utf8");
  let out;
  try {
    out = { ok: true, payments: naiveParse(uri) };
  } catch (e) {
    out = { ok: false, error: String(e.message) };
  }
  process.stdout.write(JSON.stringify(out) + "\n");
});
