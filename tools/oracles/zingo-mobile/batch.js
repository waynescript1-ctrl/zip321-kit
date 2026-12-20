// One JSON array of links on stdin, one JSON array of results on stdout, in the shape
// zip321/fuzz.py compares: {ok, payments:[{index, address, amount_zat, memo_hex, label, message}]}
// or {ok:false, error:<Zingo's errorKey>}. Runs build/zingo-uri.cjs (see build.js).
const fs = require('fs');
const path = require('path');
const [webJs] = process.argv.slice(2);
process.env.ZIP321_WEB_JS = path.resolve(webJs);
const mod = require(path.join(__dirname, 'build', 'zingo-uri.cjs'));
const parseZcashURI = mod.default || mod;
const server = { chainName: 'main' };

// Zingo keeps the amount as a JS number (parseFloat). It is turned into zatoshis the way
// app/utils/Utils.ts builds the send: (amount * 10 ** 8).toFixed(0).
const zat = (a) => (a === undefined ? null : (a * 10 ** 8).toFixed(0));

(async () => {
  const uris = JSON.parse(fs.readFileSync(0, 'utf8'));
  const out = [];
  for (const u of uris) {
    try {
      const r = await parseZcashURI(u, server);
      if (r.kind !== 'paymentTarget') { out.push({ ok: false, error: r.errorKey }); continue; }
      const t = r.target;
      out.push({ ok: true, payments: [{ index: 0, address: t.address ?? null, amount_zat: zat(t.amount),
        memo_hex: t.memoString === undefined ? null : Buffer.from(t.memoString, 'utf8').toString('hex'),
        label: t.label ?? null, message: t.message ?? null }] });
    } catch (e) { out.push({ crash: String((e && e.message) || e).slice(0, 200) }); }
  }
  process.stdout.write(JSON.stringify(out));
})();
