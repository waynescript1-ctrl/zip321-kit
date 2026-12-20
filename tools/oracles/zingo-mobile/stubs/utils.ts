// Stand-in for zingo-mobile's `@app/utils`. The app's Utils.isValidAddress and
// isValidOrchardOrSaplingAddress call zingolib's parse_address through the native
// RustFFI module, which cannot load in node. Their decision logic is kept as written
// in app/utils/Utils.ts (valid = decoded and on the server's chain; memo allowed =
// decoded, not transparent, not TEX, on the server's chain); only the decoding is
// done by this kit's address decoder (web/zip321.js) instead of zingolib.
// eslint-disable-next-line @typescript-eslint/no-var-requires
const Z = require(process.env.ZIP321_WEB_JS as string);

const decode = (address: string): { kind: string; network: string } | null => {
  try {
    const i = Z.decodeAddress(address);
    return { kind: i.kind, network: i.network };
  } catch {
    return null;
  }
};

const Utils = {
  async isValidAddress(address: string, serverChainName: string) {
    const i = decode(address);
    return { isValid: !!i && i.network === serverChainName, shieldedOnlyUA: '', reach: 'payable' };
  },
  async isValidOrchardOrSaplingAddress(address: string, serverChainName: string) {
    const i = decode(address);
    return !!i && i.kind !== 'p2pkh' && i.kind !== 'p2sh' && i.kind !== 'tex' && i.network === serverChainName;
  },
};
export default Utils;
