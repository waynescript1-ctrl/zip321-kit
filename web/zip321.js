/*
 * zip321.js - strict ZIP 321 parser/builder for browsers and Node.js.
 * A line-by-line port of the Python package `zip321` (same error codes,
 * same decisions); both are checked against the same conformance vectors.
 * No dependencies: SHA-256 and BLAKE2b are implemented below.
 * MIT License.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Zip321 = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // ------------------------------------------------------------ errors
  class Zip321Error extends Error {
    constructor(code, detail, param) {
      super(code + (param ? " (" + param + ")" : "") + (detail ? ": " + detail : ""));
      this.code = code;
      this.detail = detail || "";
      this.param = param || null;
    }
  }
  function E(code, detail, param) { return new Zip321Error(code, detail, param); }
  class EncodingError extends Error {}

  // ------------------------------------------------------------ bytes
  function concat() {
    let n = 0;
    for (const a of arguments) n += a.length;
    const out = new Uint8Array(n);
    let o = 0;
    for (const a of arguments) { out.set(a, o); o += a.length; }
    return out;
  }
  function eq(a, b) {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
    return true;
  }
  function hex(b) { return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join(""); }
  function fromHex(s) {
    const out = new Uint8Array(s.length / 2);
    for (let i = 0; i < out.length; i++) out[i] = parseInt(s.substr(2 * i, 2), 16);
    return out;
  }
  function ascii(s) { return Uint8Array.from(s, (c) => c.charCodeAt(0)); }
  const utf8enc = new TextEncoder();

  // ------------------------------------------------------------ SHA-256
  const K256 = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]);
  function sha256(msg) {
    const h = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
    const l = msg.length;
    const padded = new Uint8Array(((l + 9 + 63) >> 6) << 6);
    padded.set(msg);
    padded[l] = 0x80;
    const dv = new DataView(padded.buffer);
    dv.setUint32(padded.length - 4, (l * 8) >>> 0);
    dv.setUint32(padded.length - 8, Math.floor((l * 8) / 4294967296));
    const w = new Uint32Array(64);
    const rotr = (x, n) => (x >>> n) | (x << (32 - n));
    for (let off = 0; off < padded.length; off += 64) {
      for (let i = 0; i < 16; i++) w[i] = dv.getUint32(off + 4 * i);
      for (let i = 16; i < 64; i++) {
        const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
      }
      let [a, b, c, d, e, f, g, hh] = h;
      for (let i = 0; i < 64; i++) {
        const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        const ch = (e & f) ^ (~e & g);
        const t1 = (hh + S1 + ch + K256[i] + w[i]) >>> 0;
        const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        const mj = (a & b) ^ (a & c) ^ (b & c);
        const t2 = (S0 + mj) >>> 0;
        hh = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
      }
      h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
    }
    const out = new Uint8Array(32);
    const odv = new DataView(out.buffer);
    for (let i = 0; i < 8; i++) odv.setUint32(4 * i, h[i]);
    return out;
  }

  // ------------------------------------------------------------ BLAKE2b (BigInt, with personalization)
  const M64 = (1n << 64n) - 1n;
  const B2_IV = [0x6a09e667f3bcc908n, 0xbb67ae8584caa73bn, 0x3c6ef372fe94f82bn, 0xa54ff53a5f1d36f1n,
    0x510e527fade682d1n, 0x9b05688c2b3e6c1fn, 0x1f83d9abfb41bd6bn, 0x5be0cd19137e2179n];
  const SIGMA = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15], [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
    [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4], [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
    [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13], [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
    [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11], [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
    [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5], [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0]];
  const rotr64 = (x, n) => ((x >> n) | (x << (64n - n))) & M64;
  function le64(b, o) {
    let x = 0n;
    for (let i = 7; i >= 0; i--) x = (x << 8n) | BigInt(b[o + i]);
    return x;
  }
  function blake2b(input, outlen, person) {
    const h = B2_IV.slice();
    h[0] ^= 0x01010000n ^ BigInt(outlen);
    if (person) {
      const p = new Uint8Array(16);
      p.set(person);
      h[6] ^= le64(p, 0);
      h[7] ^= le64(p, 8);
    }
    const blocks = Math.max(1, Math.ceil(input.length / 128));
    for (let bi = 0; bi < blocks; bi++) {
      const block = new Uint8Array(128);
      block.set(input.subarray(bi * 128, bi * 128 + 128));
      const last = bi === blocks - 1;
      const t = BigInt(last ? input.length : (bi + 1) * 128);
      const m = [];
      for (let i = 0; i < 16; i++) m.push(le64(block, 8 * i));
      const v = h.concat(B2_IV);
      v[12] ^= t & M64;
      v[13] ^= t >> 64n;
      if (last) v[14] ^= M64;
      const G = (a, b, c, d, x, y) => {
        v[a] = (v[a] + v[b] + x) & M64; v[d] = rotr64(v[d] ^ v[a], 32n);
        v[c] = (v[c] + v[d]) & M64; v[b] = rotr64(v[b] ^ v[c], 24n);
        v[a] = (v[a] + v[b] + y) & M64; v[d] = rotr64(v[d] ^ v[a], 16n);
        v[c] = (v[c] + v[d]) & M64; v[b] = rotr64(v[b] ^ v[c], 63n);
      };
      for (let r = 0; r < 12; r++) {
        const s = SIGMA[r % 10];
        G(0, 4, 8, 12, m[s[0]], m[s[1]]); G(1, 5, 9, 13, m[s[2]], m[s[3]]);
        G(2, 6, 10, 14, m[s[4]], m[s[5]]); G(3, 7, 11, 15, m[s[6]], m[s[7]]);
        G(0, 5, 10, 15, m[s[8]], m[s[9]]); G(1, 6, 11, 12, m[s[10]], m[s[11]]);
        G(2, 7, 8, 13, m[s[12]], m[s[13]]); G(3, 4, 9, 14, m[s[14]], m[s[15]]);
      }
      for (let i = 0; i < 8; i++) h[i] ^= v[i] ^ v[i + 8];
    }
    const out = new Uint8Array(64);
    for (let i = 0; i < 8; i++) for (let j = 0; j < 8; j++) out[8 * i + j] = Number((h[i] >> BigInt(8 * j)) & 0xffn);
    return out.subarray(0, outlen);
  }

  // ------------------------------------------------------------ F4Jumble (ZIP 316)
  const F4_MIN = 38, F4_MAX = (65536 + 1) * 64;
  const xor = (a, b) => a.map((x, i) => x ^ b[i]);
  function f4h(i, u, len) { return blake2b(u, len, concat(ascii("UA_F4Jumble_H"), Uint8Array.of(i, 0, 0))); }
  function f4g(i, u, len) {
    const parts = [];
    let n = 0;
    for (let j = 0; n < len; j++) {
      parts.push(blake2b(u, 64, concat(ascii("UA_F4Jumble_G"), Uint8Array.of(i, j & 0xff, j >> 8))));
      n += 64;
    }
    return concat.apply(null, parts).subarray(0, len);
  }
  function f4split(m) {
    if (m.length < F4_MIN || m.length > F4_MAX) throw new Error("F4Jumble length");
    const ll = Math.min(64, Math.floor(m.length / 2));
    return [ll, m.length - ll];
  }
  function f4jumble(m) {
    const [ll, lr] = f4split(m);
    const a = m.subarray(0, ll), b = m.subarray(ll);
    const x = xor(b, f4g(0, a, lr)), y = xor(a, f4h(0, x, ll));
    const d = xor(x, f4g(1, y, lr)), c = xor(y, f4h(1, d, ll));
    return concat(c, d);
  }
  function f4jumbleInv(m) {
    const [ll, lr] = f4split(m);
    const c = m.subarray(0, ll), d = m.subarray(ll);
    const y = xor(c, f4h(1, d, ll)), x = xor(d, f4g(1, y, lr));
    const a = xor(y, f4h(0, x, ll)), b = xor(x, f4g(0, a, lr));
    return concat(a, b);
  }

  // ------------------------------------------------------------ Bech32 / Bech32m
  const B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l";
  function polymod(values) {
    const GEN = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3];
    let chk = 1;
    for (const v of values) {
      const top = chk >>> 25;
      chk = (((chk & 0x1ffffff) << 5) ^ v) >>> 0;
      for (let i = 0; i < 5; i++) if ((top >>> i) & 1) chk = (chk ^ GEN[i]) >>> 0;
    }
    return chk;
  }
  function hrpExpand(hrp) {
    const out = [];
    for (const c of hrp) out.push(c.charCodeAt(0) >> 5);
    out.push(0);
    for (const c of hrp) out.push(c.charCodeAt(0) & 31);
    return out;
  }
  function convertbits(data, from, to, pad) {
    let acc = 0, bits = 0;
    const out = [], maxv = (1 << to) - 1;
    for (const v of data) {
      acc = ((acc << from) | v) & 0xffffff;
      bits += from;
      while (bits >= to) { bits -= to; out.push((acc >> bits) & maxv); }
    }
    if (pad) { if (bits) out.push((acc << (to - bits)) & maxv); }
    else if (bits >= from || ((acc << (to - bits)) & maxv)) throw new EncodingError("invalid padding in 5-bit data");
    return out;
  }
  function bech32Decode(s) {
    for (const c of s) { const o = c.charCodeAt(0); if (o < 33 || o > 126) throw new EncodingError("character outside printable US-ASCII"); }
    if (s.toLowerCase() !== s && s.toUpperCase() !== s) throw new EncodingError("mixed upper and lower case");
    s = s.toLowerCase();
    const pos = s.lastIndexOf("1");
    if (pos < 1 || pos + 7 > s.length) throw new EncodingError("missing separator or checksum");
    const hrp = s.slice(0, pos);
    const data = [];
    for (const c of s.slice(pos + 1)) {
      const i = B32.indexOf(c);
      if (i < 0) throw new EncodingError("character '" + c + "' is not in the Bech32 alphabet");
      data.push(i);
    }
    const c = polymod(hrpExpand(hrp).concat(data));
    let variant;
    if (c === 1) variant = "bech32";
    else if (c === 0x2bc830a3) variant = "bech32m";
    else throw new EncodingError("checksum mismatch");
    return [hrp, Uint8Array.from(convertbits(data.slice(0, -6), 5, 8, false)), variant];
  }
  function bech32Encode(hrp, payload, variant) {
    const data = convertbits(payload, 8, 5, true);
    const pm = polymod(hrpExpand(hrp).concat(data, [0, 0, 0, 0, 0, 0])) ^ (variant === "bech32m" ? 0x2bc830a3 : 1);
    let out = hrp + "1";
    for (const d of data) out += B32[d];
    for (let i = 0; i < 6; i++) out += B32[(pm >>> (5 * (5 - i))) & 31];
    return out;
  }

  // ------------------------------------------------------------ Base58Check
  const B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
  function base58Decode(s) {
    let n = 0n;
    for (const c of s) {
      const i = B58.indexOf(c);
      if (i < 0) throw new EncodingError("character '" + c + "' is not in the Base58 alphabet");
      n = n * 58n + BigInt(i);
    }
    const bytes = [];
    while (n > 0n) { bytes.unshift(Number(n & 0xffn)); n >>= 8n; }
    let z = 0;
    while (z < s.length && s[z] === "1") z++;
    return concat(new Uint8Array(z), Uint8Array.from(bytes));
  }
  function base58Encode(b) {
    let n = 0n;
    for (const x of b) n = (n << 8n) | BigInt(x);
    let out = "";
    while (n > 0n) { out = B58[Number(n % 58n)] + out; n /= 58n; }
    let z = 0;
    while (z < b.length && b[z] === 0) z++;
    return "1".repeat(z) + out;
  }
  function base58checkDecode(s) {
    const raw = base58Decode(s);
    if (raw.length < 5) throw new EncodingError("too short for Base58Check");
    const body = raw.subarray(0, raw.length - 4);
    if (!eq(sha256(sha256(body)).subarray(0, 4), raw.subarray(raw.length - 4))) throw new EncodingError("checksum mismatch");
    return body;
  }
  function base58checkEncode(body) { return base58Encode(concat(body, sha256(sha256(body)).subarray(0, 4))); }

  // ------------------------------------------------------------ base64url (strict, unpadded)
  const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  function b64urlEncode(b) {
    let out = "";
    for (let i = 0; i < b.length; i += 3) {
      const n = (b[i] << 16) | ((b[i + 1] || 0) << 8) | (b[i + 2] || 0);
      const k = Math.min(3, b.length - i) + 1;
      for (let j = 0; j < k; j++) out += B64[(n >> (18 - 6 * j)) & 63];
    }
    return out;
  }
  function b64urlDecode(s) {
    for (const c of s) {
      if (c === "+" || c === "/") throw new EncodingError("character '" + c + "' belongs to standard base64, not base64url");
      if (c === "=") throw new EncodingError("padding '=' is not allowed");
      if (B64.indexOf(c) < 0) throw new EncodingError("character '" + c + "' is not in the base64url alphabet");
    }
    if (s.length % 4 === 1) throw new EncodingError("impossible length for base64url");
    const out = [];
    for (let i = 0; i < s.length; i += 4) {
      const chunk = s.slice(i, i + 4);
      let n = 0;
      for (const c of chunk) n = (n << 6) | B64.indexOf(c);
      n <<= 6 * (4 - chunk.length);
      const nbytes = chunk.length < 4 ? chunk.length - 1 : 3;
      const full = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
      if (chunk.length < 4 && full.slice(nbytes).some((x) => x)) throw new EncodingError("non-canonical encoding (unused bits are not zero)");
      for (let j = 0; j < nbytes; j++) out.push(full[j]);
    }
    return Uint8Array.from(out);
  }

  // ------------------------------------------------------------ addresses
  const T_PREFIX = { "1cb8": ["p2pkh", "main"], "1cbd": ["p2sh", "main"], "1d25": ["p2pkh", "test"], "1cba": ["p2sh", "test"] };
  const SPROUT_PREFIX = { "169a": "main", "16b6": "test" };
  const SAPLING_HRP = { zs: "main", ztestsapling: "test", zregtestsapling: "regtest" };
  const TEX_HRP = { tex: "main", textest: "test" };
  const UA_HRP = {};
  for (const [p, rev] of [["u", 0], ["zu", 2], ["tu", 2]]) {
    UA_HRP[p] = ["main", rev, p]; UA_HRP[p + "test"] = ["test", rev, p]; UA_HRP[p + "regtest"] = ["regtest", rev, p];
  }
  const TC_NAMES = { 0: "p2pkh", 1: "p2sh", 2: "sapling", 3: "orchard" };
  const RECV_LEN = { 0: 20, 1: 20, 2: 43, 3: 43 };
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

  function info(address, kind, network, receivers, revision, metadata) {
    receivers = receivers || [];
    const canMemo = kind === "sapling" || (kind === "unified" && (receivers.includes("sapling") || receivers.includes("orchard")));
    const o = { address, kind, network, canReceiveMemo: canMemo, hasOrchard: kind === "unified" && receivers.includes("orchard") };
    if (kind === "unified") { o.receivers = receivers; o.revision = revision; o.metadata = metadata || {}; }
    return o;
  }
  const badAddr = (d) => E("INVALID_ADDRESS", d);

  function readCompact(buf, pos) {
    if (pos >= buf.length) throw badAddr("truncated unified address item");
    const first = buf[pos];
    if (first < 0xfd) return [first, pos + 1];
    const size = first === 0xfd ? 2 : first === 0xfe ? 4 : 8;
    if (pos + 1 + size > buf.length) throw badAddr("truncated compactSize");
    let v = 0;
    for (let i = size - 1; i >= 0; i--) v = v * 256 + buf[pos + 1 + i];
    const min = size === 2 ? 0xfd : size === 4 ? 0x10000 : 0x100000000;
    if (v < min) throw badAddr("non-canonical compactSize");
    return [v, pos + 1 + size];
  }
  function writeCompact(n) {
    if (n < 0xfd) return Uint8Array.of(n);
    if (n <= 0xffff) return Uint8Array.of(0xfd, n & 255, n >> 8);
    throw new Error("unsupported length");
  }

  function decodeUnified(addr, hrp, payload, variant) {
    const [network, revision, flavour] = UA_HRP[hrp];
    if (variant !== "bech32m") throw badAddr("unified addresses use Bech32m, not Bech32");
    if (payload.length < F4_MIN || payload.length > F4_MAX) throw badAddr("unified address has an impossible length");
    let raw = f4jumbleInv(payload);
    const padding = new Uint8Array(16);
    padding.set(ascii(hrp));
    if (!eq(raw.subarray(raw.length - 16), padding)) throw badAddr("unified address padding does not match its prefix (corrupted or wrong network)");
    raw = raw.subarray(0, raw.length - 16);
    let pos = 0, last = -1;
    const receivers = [], metadata = {}, typecodes = [];
    while (pos < raw.length) {
      let tc, ln;
      [tc, pos] = readCompact(raw, pos);
      [ln, pos] = readCompact(raw, pos);
      if (pos + ln > raw.length) throw badAddr("unified address item runs past the end");
      const value = raw.subarray(pos, pos + ln);
      pos += ln;
      if (tc <= last) throw badAddr("unified address items are not in ascending typecode order (or repeat)");
      last = tc;
      typecodes.push(tc);
      if (own(RECV_LEN, tc)) {
        if (ln !== RECV_LEN[tc]) throw badAddr(TC_NAMES[tc] + " receiver has length " + ln);
        receivers.push(TC_NAMES[tc]);
      } else if (tc >= 0xc0 && tc <= 0xfc) {
        if (tc >= 0xe0) {
          if (revision === 0) throw badAddr("revision 0 unified address carries MUST-understand metadata");
          let v = 0;
          for (let i = value.length - 1; i >= 0; i--) v = v * 256 + value[i];
          if (tc === 0xe0 && ln === 4) metadata.expiry_height = v;
          else if (tc === 0xe1 && ln === 8) metadata.expiry_time = v;
          else throw badAddr("unsupported MUST-understand metadata typecode 0x" + tc.toString(16).toUpperCase());
        }
      } else receivers.push("unknown-0x" + tc.toString(16).toUpperCase());
    }
    const has = (t) => typecodes.includes(t);
    if (!typecodes.some((t) => !(t >= 0xc0 && t <= 0xfc))) throw badAddr("unified address has no receivers");
    if (has(0) && has(1)) throw badAddr("unified address has both P2PKH and P2SH receivers");
    if (revision === 0 && !(has(2) || has(3))) throw badAddr("revision 0 unified address has no shielded receiver");
    if (flavour === "zu" && (has(0) || has(1))) throw badAddr("'zu' unified address must not contain transparent receivers");
    return info(addr, "unified", network, receivers, revision, metadata);
  }

  function decodeAddress(addr) {
    if (!addr) throw E("EMPTY_ADDRESS");
    if (!/^[A-Za-z0-9]+$/.test(addr)) throw E("ADDRESS_SYNTAX", "addresses contain only letters and digits");
    if (addr.includes("1")) {
      let dec = null, err = "";
      try { dec = bech32Decode(addr); } catch (e) { if (!(e instanceof EncodingError)) throw e; err = e.message; }
      if (dec) {
        const [hrp, payload, variant] = dec;
        if (own(SAPLING_HRP, hrp)) {
          if (variant !== "bech32") throw badAddr("Sapling addresses use Bech32, not Bech32m");
          if (payload.length !== 43) throw badAddr("Sapling address payload must be 43 bytes");
          return info(addr, "sapling", SAPLING_HRP[hrp]);
        }
        if (own(TEX_HRP, hrp)) {
          if (variant !== "bech32m") throw badAddr("TEX addresses use Bech32m");
          if (payload.length !== 20) throw badAddr("TEX address payload must be 20 bytes");
          return info(addr, "tex", TEX_HRP[hrp]);
        }
        if (own(UA_HRP, hrp)) return decodeUnified(addr, hrp, payload, variant);
        throw badAddr("unknown address prefix '" + hrp + "'");
      }
      const lower = addr.toLowerCase();
      const known = Object.keys(SAPLING_HRP).concat(Object.keys(TEX_HRP), Object.keys(UA_HRP));
      if (known.some((h) => lower.startsWith(h + "1"))) throw badAddr(err);
    }
    let body;
    try { body = base58checkDecode(addr); } catch (e) {
      if (!(e instanceof EncodingError)) throw e;
      throw badAddr("not a known address format (" + e.message + ")");
    }
    const prefix = hex(body.subarray(0, 2));
    if (own(SPROUT_PREFIX, prefix)) throw E("SPROUT_NOT_ALLOWED", "Sprout address");
    if (own(T_PREFIX, prefix)) {
      if (body.length !== 22) throw badAddr("transparent address payload must be 20 bytes");
      return info(addr, T_PREFIX[prefix][0], T_PREFIX[prefix][1]);
    }
    throw badAddr("unknown Base58Check prefix");
  }

  function guessKind(addr) {
    const a = addr.toLowerCase();
    if (a.startsWith("tex1") || a.startsWith("textest1")) return "tex";
    if (addr.startsWith("t1") || addr.startsWith("tm")) return "p2pkh";
    if (addr.startsWith("t3") || addr.startsWith("t2")) return "p2sh";
    if (["zs1", "ztestsapling1", "zregtestsapling1"].some((p) => a.startsWith(p))) return "sapling";
    if (["u1", "utest1", "uregtest1", "zu1", "zutest1", "tu1", "tutest1"].some((p) => a.startsWith(p))) return "unified";
    return null;
  }

  function encodeUnified(hrp, items) {
    const parts = [];
    for (const tc of Object.keys(items).map(Number).sort((x, y) => x - y)) parts.push(writeCompact(tc), writeCompact(items[tc].length), items[tc]);
    const pad = new Uint8Array(16);
    pad.set(ascii(hrp));
    parts.push(pad);
    return bech32Encode(hrp, f4jumble(concat.apply(null, parts)), "bech32m");
  }

  // ------------------------------------------------------------ URI
  const ZAT = 100000000n, MAX_ZAT = 21000000n * ZAT, MEMO_MAX = 512, ASSET_V0_LEN = 75;
  const KNOWN = ["address", "amount", "memo", "label", "message", "req-asset"];
  const KEY_RE = /^([A-Za-z][A-Za-z0-9+\-]*)(?:\.([0-9]*))?$/;
  const AMOUNT_RE = /^([0-9]+)(?:\.([0-9]+))?$/;
  const UNRESERVED = /[A-Za-z0-9\-._~]/;
  const QCHAR = /[A-Za-z0-9\-._~!$'()*+,;:@]/;

  function parseAmount(s, param) {
    param = param || "amount";
    if (s.includes("%")) throw E("PERCENT_NOT_ALLOWED", "percent-encoding inside an amount", param);
    const m = AMOUNT_RE.exec(s);
    if (!m) throw E("INVALID_AMOUNT", "'" + s + "' is not digits[.digits]", param);
    const frac = m[2] || "";
    if (frac.length > 8) throw E("AMOUNT_TOO_MANY_DECIMALS", frac.length + " decimals", param);
    const zat = BigInt(m[1]) * ZAT + BigInt(frac.padEnd(8, "0") || "0");
    if (zat > MAX_ZAT) throw E("AMOUNT_TOO_LARGE", s, param);
    return zat;
  }
  function formatAmount(zat) {
    zat = BigInt(zat);
    if (zat < 0n) throw E("INVALID_AMOUNT", String(zat));
    if (zat > MAX_ZAT) throw E("AMOUNT_TOO_LARGE", String(zat));
    const whole = zat / ZAT, frac = (zat % ZAT).toString().padStart(8, "0").replace(/0+$/, "");
    return frac ? whole + "." + frac : String(whole);
  }
  function decodeMemo(s, param) {
    param = param || "memo";
    if (s.includes("%")) throw E("PERCENT_NOT_ALLOWED", "percent-encoding inside a memo", param);
    let memo;
    try { memo = b64urlDecode(s); } catch (e) { if (e instanceof EncodingError) throw E("INVALID_MEMO", e.message, param); throw e; }
    if (memo.length > MEMO_MAX) throw E("MEMO_TOO_LONG", memo.length + " bytes", param);
    return memo;
  }
  function encodeMemo(memo) {
    if (typeof memo === "string") memo = utf8enc.encode(memo);
    if (memo.length > MEMO_MAX) throw E("MEMO_TOO_LONG", memo.length + " bytes", "memo");
    return b64urlEncode(memo);
  }
  function decodeAsset(s, param) {
    param = param || "req-asset";
    let raw;
    try { raw = b64urlDecode(s); } catch (e) { if (e instanceof EncodingError) throw E("INVALID_ASSET", e.message, param); throw e; }
    if (!raw.length) throw E("INVALID_ASSET", "empty value", param);
    if (raw[0] !== 0) throw E("ASSET_UNSUPPORTED_VERSION", "version byte 0x" + raw[0].toString(16).padStart(2, "0"), param);
    if (raw.length !== ASSET_V0_LEN) throw E("INVALID_ASSET", "version 0 needs 75 bytes, got " + raw.length, param);
    let value = 0n;
    for (let i = 8; i >= 1; i--) value = (value << 8n) | BigInt(raw[i]);
    return { version: 0, value, assetId: raw.subarray(9) };
  }
  function encodeAsset(asset) {
    const b = new Uint8Array(9);
    let v = BigInt(asset.value);
    for (let i = 1; i <= 8; i++) { b[i] = Number(v & 0xffn); v >>= 8n; }
    if (asset.version !== 0 || asset.assetId.length !== 66) throw E("INVALID_ASSET", "only version 0 with a 66-byte asset id is supported");
    return b64urlEncode(concat(b, asset.assetId));
  }

  function checkQchars(s, param) {
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (c === "%") {
        if (i + 3 > s.length) throw E("INVALID_PERCENT_ENCODING", "truncated escape at position " + i, param);
        if (!/^[0-9A-Fa-f]{2}$/.test(s.substr(i + 1, 2))) throw E("INVALID_PERCENT_ENCODING", "bad escape '" + s.substr(i, 3) + "'", param);
        i += 2;
        continue;
      }
      if (!QCHAR.test(c)) throw E("INVALID_CHARACTER", "character '" + c + "' is not allowed in a value", param);
    }
  }
  function pctDecode(s, param) {
    checkQchars(s, param);
    const bytes = [];
    for (let i = 0; i < s.length; i++) {
      if (s[i] === "%") { bytes.push(parseInt(s.substr(i + 1, 2), 16)); i += 2; } else bytes.push(s.charCodeAt(i));
    }
    try { return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(Uint8Array.from(bytes)); } catch (e) { throw E("INVALID_UTF8", "", param); }
  }
  function pctEncode(text) {
    let out = "";
    for (const ch of text) {
      if (UNRESERVED.test(ch)) out += ch;
      else for (const b of utf8enc.encode(ch)) out += "%" + b.toString(16).toUpperCase().padStart(2, "0");
    }
    return out;
  }
  function checkAddressSyntax(v, param) {
    if (v === "") throw E("EMPTY_ADDRESS", "", param);
    if (v.includes("%")) throw E("PERCENT_NOT_ALLOWED", "percent-encoding inside an address", param);
    const bad = v.match(/[^A-Za-z0-9]/);
    if (bad) throw E("ADDRESS_SYNTAX", "character '" + bad[0] + "'", param);
  }

  function parse(uri, opts) {
    opts = opts || {};
    const network = opts.network || null;
    const checkAddresses = opts.checkAddresses !== false;
    if (typeof uri !== "string") throw new TypeError("uri must be a string");
    if (uri.slice(0, 6).toLowerCase() !== "zcash:") throw E("NOT_ZCASH_URI");
    const rest = uri.slice(6);
    if (rest.startsWith("//")) throw E("AUTHORITY_NOT_ALLOWED");
    for (const c of rest) {
      const o = c.codePointAt(0);
      if (c === "#" || o < 0x21 || o > 0x7e) throw E("INVALID_CHARACTER", "character '" + c + "' cannot appear in a ZIP 321 URI");
    }
    const q = rest.indexOf("?");
    const path = q < 0 ? rest : rest.slice(0, q);
    const query = q < 0 ? null : rest.slice(q + 1);
    if (!path && query === null) throw E("EMPTY_REQUEST");

    const params = new Map(); // "index|name" -> {index, name, value, key}
    if (path) {
      checkAddressSyntax(path, "address");
      params.set("0|address", { index: 0, name: "address", value: path, key: "address" });
    }
    if (query !== null) {
      for (const part of query.split("&")) {
        if (part === "") continue;
        const e = part.indexOf("=");
        const key = e < 0 ? part : part.slice(0, e);
        const value = e < 0 ? null : part.slice(e + 1);
        if (key.includes("%")) throw E("PERCENT_NOT_ALLOWED", "percent-encoding inside a parameter name", key);
        const m = KEY_RE.exec(key);
        if (!m) throw E("INVALID_PARAM_NAME", "'" + key + "'", key);
        const name = m[1].toLowerCase(), idx = m[2];
        let index = 0;
        if (idx !== undefined) {
          if (idx === "" || idx[0] === "0" || idx.length > 4) throw E("INVALID_PARAM_INDEX", "'" + idx + "'", key);
          index = Number(idx);
        }
        if (KNOWN.includes(name) && value === null) throw E("VALUELESS_PARAM", "", key);
        const slot = index + "|" + name;
        if (params.has(slot)) throw E("DUPLICATE_PARAM", "", key);
        params.set(slot, { index, name, value, key });
      }
    }

    const payments = new Map();
    const pending = new Map();
    for (const p of params.values()) {
      if (p.name === "address") {
        checkAddressSyntax(p.value || "", p.key);
        payments.set(p.index, { index: p.index, address: p.value, amountZat: null, memo: null, label: null, message: null, asset: null, other: {}, info: null });
      } else {
        if (!pending.has(p.index)) pending.set(p.index, []);
        pending.get(p.index).push(p);
      }
    }
    const pendingIdx = Array.from(pending.keys()).sort((a, b) => a - b);
    for (const index of pendingIdx) {
      const items = pending.get(index);
      for (const p of items) {
        const v = p.value || "";
        if (p.name === "amount") parseAmount(v, p.key);
        else if (p.name === "memo") decodeMemo(v, p.key);
        else if (p.name === "req-asset") decodeAsset(v, p.key);
        else if (p.name === "label" || p.name === "message") pctDecode(v, p.key);
        else {
          if (p.value !== null) checkQchars(p.value, p.key);
          if (p.name.startsWith("req-")) throw E("UNKNOWN_REQUIRED_PARAM", "", p.key);
        }
      }
      if (!payments.has(index)) throw E("MISSING_ADDRESS", "no address" + (index === 0 ? "" : "." + index), items[0].key);
    }
    if (!payments.size) throw E("NO_PAYMENTS");
    for (const index of pendingIdx) {
      const pay = payments.get(index);
      for (const p of pending.get(index)) {
        const v = p.value || "";
        if (p.name === "amount") pay.amountZat = parseAmount(v, p.key);
        else if (p.name === "memo") pay.memo = decodeMemo(v, p.key);
        else if (p.name === "req-asset") pay.asset = decodeAsset(v, p.key);
        else if (p.name === "label") pay.label = pctDecode(v, p.key);
        else if (p.name === "message") pay.message = pctDecode(v, p.key);
        else pay.other[p.key] = p.value === null ? null : pctDecode(p.value, p.key);
      }
    }
    const ordered = Array.from(payments.keys()).sort((a, b) => a - b).map((i) => payments.get(i));
    const nets = new Set();
    for (const p of ordered) {
      const sfx = p.index === 0 ? "" : "." + p.index;
      let kind, memoOk, orchard;
      if (checkAddresses) {
        try { p.info = decodeAddress(p.address); } catch (e) { if (e instanceof Zip321Error) throw E(e.code, e.detail, "address" + sfx); throw e; }
        kind = p.info.kind; memoOk = p.info.canReceiveMemo; orchard = p.info.hasOrchard;
        nets.add(p.info.network);
        if (network && p.info.network !== network) throw E("NETWORK_MISMATCH", p.info.network + " address, expected " + network, "address" + sfx);
      } else {
        kind = guessKind(p.address);
        memoOk = !["p2pkh", "p2sh", "tex"].includes(kind);
        orchard = kind === null || kind === "unified";
      }
      if (p.memo !== null && !memoOk) throw E("MEMO_ON_TRANSPARENT", kind + " address cannot receive a memo", "memo" + sfx);
      if (p.asset !== null) {
        if (p.amountZat !== null) throw E("AMOUNT_WITH_ASSET", "", "req-asset" + sfx);
        if (!orchard) throw E("ASSET_REQUIRES_ORCHARD", kind + " address", "req-asset" + sfx);
      }
    }
    if (nets.size > 1) throw E("MIXED_NETWORKS", Array.from(nets).sort().join(", "));
    return { payments: ordered };
  }

  function validate(uri, opts) {
    try { parse(uri, opts); return null; } catch (e) { if (e instanceof Zip321Error) return e; throw e; }
  }

  // payments: [{address, amount (ZEC string) | amountZat, memo (string|Uint8Array), label, message}]
  function build(payments, opts) {
    if (!Array.isArray(payments)) payments = [payments];
    if (!payments.length) throw E("NO_PAYMENTS");
    const parts = [];
    let path = "";
    const single = payments.length === 1;
    payments.forEach((p, i) => {
      const sfx = i === 0 ? "" : "." + i;
      checkAddressSyntax(p.address || "", "address" + sfx);
      if (single) path = p.address; else parts.push("address" + sfx + "=" + p.address);
      let zat = p.amountZat != null ? BigInt(p.amountZat) : null;
      if (zat === null && p.amount != null && p.amount !== "") zat = parseAmount(String(p.amount), "amount" + sfx);
      if (zat !== null) parts.push("amount" + sfx + "=" + formatAmount(zat));
      if (p.asset) parts.push("req-asset" + sfx + "=" + encodeAsset(p.asset));
      if (p.memo != null) parts.push("memo" + sfx + "=" + encodeMemo(p.memo));
      if (p.label != null) parts.push("label" + sfx + "=" + pctEncode(p.label));
      if (p.message != null) parts.push("message" + sfx + "=" + pctEncode(p.message));
    });
    const uri = "zcash:" + path + (parts.length ? "?" + parts.join("&") : "");
    parse(uri, opts);
    return uri;
  }

  // JSON shape used by the conformance adapter (same as the Python one)
  function toJSON(req) {
    return {
      ok: true,
      payments: req.payments.map((p) => {
        const o = {
          index: p.index, address: p.address,
          amount_zat: p.amountZat === null ? null : p.amountZat.toString(),
          memo_hex: p.memo === null ? null : hex(p.memo),
          label: p.label, message: p.message,
          asset: p.asset === null ? null : { version: p.asset.version, value: p.asset.value.toString(), asset_id_hex: hex(p.asset.assetId) },
        };
        if (Object.keys(p.other).length) o.other_params = p.other;
        return o;
      }),
    };
  }

  // Shielded-only guard (same rules as zip321/shielded.py): transparent and TEX
  // recipients, and Unified Addresses with a P2PKH or P2SH receiver (ZIP 316).
  function transparentParts(info) {
    if (info.kind === "p2pkh" || info.kind === "p2sh" || info.kind === "tex") return [info.kind];
    if (info.kind === "unified") return info.receivers.filter((r) => r === "p2pkh" || r === "p2sh");
    return [];
  }
  function shieldedOnlyIssues(req) {
    const out = [];
    req.payments.forEach((p, i) => {
      const inf = p.info || decodeAddress(p.address);
      const parts = transparentParts(inf);
      if (parts.length) out.push({ payment: i + 1, paramindex: p.index, address: p.address, kind: inf.kind, transparent: parts,
        code: inf.kind === "unified" ? "UA_TRANSPARENT_RECEIVER" : "TRANSPARENT_ADDRESS" });
    });
    return out;
  }
  // --require-orchard (zip321/shielded.py require_orchard_issues): every recipient without an Orchard receiver (ZIP 316).
  function receiversOf(info) {
    if (info.kind === "unified") return info.receivers.slice();
    return [info.kind === "tex" ? "p2pkh" : info.kind];
  }
  function requireOrchardIssues(req) {
    const out = [];
    req.payments.forEach((p, i) => {
      const inf = p.info || decodeAddress(p.address);
      if (!inf.hasOrchard) out.push({ payment: i + 1, paramindex: p.index, address: p.address, kind: inf.kind, transparent: receiversOf(inf), code: "NO_ORCHARD_RECEIVER" });
    });
    return out;
  }

  // Text safety warnings for memo, label and message (same rules as zip321/textsafety.py).
  // Code point ranges, not \p{...}, so the result does not depend on the engine's Unicode version.
  const LABEL_MAX = 64;
  const inRanges = (cp, rs) => rs.some(([lo, hi]) => lo <= cp && cp <= hi);
  const BIDI_R = [[0x202a, 0x202e], [0x2066, 0x2069]];
  const INVISIBLE_R = [[0x0000, 0x0008], [0x000b, 0x000c], [0x000e, 0x001f], [0x007f, 0x009f], [0x00ad, 0x00ad], [0x034f, 0x034f],
    [0x061c, 0x061c], [0x115f, 0x1160], [0x17b4, 0x17b5], [0x180b, 0x180f], [0x200b, 0x200f], [0x2060, 0x2064], [0x206a, 0x206f],
    [0x3164, 0x3164], [0xfeff, 0xfeff], [0xffa0, 0xffa0], [0xfff9, 0xfffb], [0x1d173, 0x1d17a], [0xe0000, 0xe007f]];
  const SCRIPTS = [
    ["Latin", [[0x41, 0x5a], [0x61, 0x7a], [0xaa, 0xaa], [0xba, 0xba], [0xc0, 0xd6], [0xd8, 0xf6], [0xf8, 0x24f], [0x1e00, 0x1eff],
      [0x2c60, 0x2c7f], [0xa720, 0xa7ff], [0xff21, 0xff3a], [0xff41, 0xff5a]]],
    ["Cyrillic", [[0x400, 0x52f], [0x1c80, 0x1c8f], [0x2de0, 0x2dff], [0xa640, 0xa69f]]],
    ["Greek", [[0x370, 0x373], [0x376, 0x377], [0x37b, 0x37d], [0x37f, 0x37f], [0x386, 0x386], [0x388, 0x3ff], [0x1f00, 0x1fff]]],
  ];
  const LINK_OR_BECH32 = /zcash:|(?<![0-9A-Za-z])[tuz][a-z]{0,16}1[02-9ac-hj-np-z]{38,}(?![0-9A-Za-z])/i;
  const BASE58_T = /(?<![0-9A-Za-z])t[1-9A-HJ-NP-Za-km-z]{34}(?![0-9A-Za-z])/;
  function embeddedAddress(text) {
    const a = LINK_OR_BECH32.exec(text), b = BASE58_T.exec(text);
    const m = a && (!b || a.index <= b.index) ? a : b;
    if (!m) return null;
    return m[0].length <= 24 ? m[0] : m[0].slice(0, 14) + "…" + m[0].slice(-6);
  }
  const emojiish = (cp) => cp !== undefined && ((cp >= 0x1f000 && cp <= 0x1faff) || (cp >= 0x2600 && cp <= 0x27bf) || (cp >= 0x2b00 && cp <= 0x2bff) || cp === 0xfe0f);
  const joining = (cp) => cp !== undefined && cp >= 0x0600 && cp <= 0x0dff;
  const uplus = (cp) => "U+" + cp.toString(16).toUpperCase().padStart(4, "0");
  const scriptOf = (cp) => { for (const [n, rs] of SCRIPTS) if (inRanges(cp, rs)) return n; return null; };
  function mixedScriptWord(chars) {
    let word = [], scripts = [];
    for (const ch of chars.concat([" "])) {
      const cp = ch.codePointAt(0), s = scriptOf(cp);
      if (s !== null || (word.length && cp >= 0x300 && cp <= 0x36f)) {
        word.push(ch);
        if (s !== null && !scripts.includes(s)) scripts.push(s);
        continue;
      }
      if (scripts.length > 1) return word.join("") + " (" + scripts.join("+") + ")";
      word = []; scripts = [];
    }
    return null;
  }
  function textWarnings(text) {
    const chars = Array.from(text), cps = chars.map((c) => c.codePointAt(0));
    const bidi = [], invisible = [];
    cps.forEach((cp, i) => {
      if (inRanges(cp, BIDI_R)) { if (!bidi.includes(uplus(cp))) bidi.push(uplus(cp)); return; }
      if (!inRanges(cp, INVISIBLE_R)) return;
      if (cp === 0x200d && emojiish(cps[i - 1]) && emojiish(cps[i + 1])) return;
      if (cp === 0x200c && joining(cps[i - 1]) && joining(cps[i + 1])) return;
      if (!invisible.includes(uplus(cp))) invisible.push(uplus(cp));
    });
    const out = [];
    if (bidi.length) out.push(["TEXT_BIDI_CONTROL", bidi.slice(0, 5).join(", ")]);
    if (invisible.length) out.push(["TEXT_INVISIBLE_CHAR", invisible.slice(0, 5).join(", ")]);
    const mixed = mixedScriptWord(chars);
    if (mixed) out.push(["TEXT_MIXED_SCRIPT", mixed]);
    const found = embeddedAddress(text);
    if (found) out.push(["TEXT_EMBEDDED_ADDRESS", found]);
    return out;
  }
  function memoAsText(memo) {
    if (memo === null) return null;
    try { return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(memo); } catch (e) { return null; }
  }
  function textSafetyIssues(req) {
    const out = [];
    req.payments.forEach((p, i) => {
      for (const [field, text] of [["memo", memoAsText(p.memo)], ["label", p.label], ["message", p.message]]) {
        if (text === null) continue;
        const param = field + (p.index === 0 ? "" : "." + p.index);
        for (const [code, detail] of textWarnings(text)) out.push({ payment: i + 1, paramindex: p.index, field, param, code, detail });
        const n = Array.from(text).length;
        if (field === "label" && n > LABEL_MAX) out.push({ payment: i + 1, paramindex: p.index, field, param, code: "LABEL_TOO_LONG", detail: n + " > " + LABEL_MAX });
      }
    });
    return out;
  }

  // Download name for a QR image: zcash-payment-<first 8 hex of SHA-256(uri)>.<ext> (as zip321/qr.py qr_filename).
  function qrFileName(uri, ext) { return "zcash-payment-" + hex(sha256(utf8enc.encode(uri))).slice(0, 8) + "." + ext; }

  return {
    parse, validate, build, toJSON, decodeAddress, parseAmount, formatAmount, decodeMemo, encodeMemo,
    transparentParts, shieldedOnlyIssues, requireOrchardIssues, textWarnings, textSafetyIssues, qrFileName,
    Zip321Error,
    _internal: { sha256, blake2b, f4jumble, f4jumbleInv, bech32Decode, bech32Encode, base58checkDecode, base58checkEncode, b64urlEncode, b64urlDecode, encodeUnified, hex, fromHex },
  };
});
