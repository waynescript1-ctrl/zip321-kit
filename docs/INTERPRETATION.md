# Interpretation notes

Where ZIP 321 leaves room, the Python library and `web/zip321.js` read it the same way. The vectors in `zip321/vectors/zip321-vectors.json` pin these readings.

- Parameter names and the scheme are matched case-insensitively (ABNF string
  literals are case-insensitive, RFC 5234 §2.3), so `AMOUNT=1` is the amount,
  not an ignored unknown parameter, and `amount=1&Amount=2` is a duplicate.
  These vectors are tagged `abnf-case`.
- `address`, `amount`, `memo`, `label`, `message`, `req-asset` without `=value`
  are rejected (`VALUELESS_PARAM`); unknown optional parameters may be valueless.
- Non-address parameters at any index need an address at that index, including
  unknown ones (`zcash:ADDR?foo.3=x` is invalid).
- Memos must be canonical base64url: non-zero unused bits are rejected, so one
  memo has exactly one encoding.
- A link that mixes mainnet and testnet addresses is rejected (`MIXED_NETWORKS`):
  one transaction cannot pay both.
- A Unified Address can take a memo only if it has a Sapling or Orchard receiver
  (relevant for ZIP 316 revision 2 `tu` addresses, which may be transparent-only).
