// Bundles zingo-mobile's ZIP 321 parser (app/uris/parseZcashURI.ts) for node, read-only
// from a zingo-mobile checkout, with the esbuild that checkout already has.
//
//   node tools/oracles/zingo-mobile/build.js [path/to/zingo-mobile]   (default C:\zz-pc or $ZINGO_MOBILE)
//
// Writes build/zingo-uri.cjs and build/source.json here; nothing is written to the checkout.
// Stubbed: `@app/AppState` (a React Native barrel; the three names the parser uses are
// re-exported from Zingo's own files) and `@app/utils` (zingolib's native parse_address,
// see stubs/utils.ts). Everything else - the parser, url-parse, js-base64, znsName - is
// Zingo's own code and dependencies.
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const src = path.resolve(process.argv[2] || process.env.ZINGO_MOBILE || 'C:\\zz-pc');
const here = __dirname;
const out = path.join(here, 'build');
const esbuild = require(path.join(src, 'node_modules', 'esbuild'));

const alias = {
  name: 'zingo-alias',
  setup(b) {
    b.onResolve({ filter: /^@app\/AppState$/ }, () => ({ path: path.join(here, 'stubs', 'AppState.ts') }));
    b.onResolve({ filter: /^@app\/utils$/ }, () => ({ path: path.join(here, 'stubs', 'utils.ts') }));
    b.onResolve({ filter: /^@zingo\/app\// }, (a) => ({ path: path.join(src, a.path.slice('@zingo/'.length)) + '.ts' }));
    b.onResolve({ filter: /^@app\// }, (a) => ({ path: path.join(src, 'app', a.path.slice(5)) + '.ts' }));
  },
};

fs.mkdirSync(out, { recursive: true });
esbuild.build({
  entryPoints: [path.join(src, 'app', 'uris', 'parseZcashURI.ts')],
  bundle: true, platform: 'node', format: 'cjs', target: 'node18',
  outfile: path.join(out, 'zingo-uri.cjs'),
  nodePaths: [path.join(src, 'node_modules')],
  plugins: [alias], logLevel: 'warning',
}).then(() => {
  let commit = null;
  try { commit = execFileSync('git', ['-C', src, 'rev-parse', 'HEAD']).toString().trim(); } catch {}
  const pkg = JSON.parse(fs.readFileSync(path.join(src, 'package.json'), 'utf8'));
  fs.writeFileSync(path.join(out, 'source.json'), JSON.stringify({ repo: 'zingo-mobile', version: pkg.version, commit }, null, 1));
  console.log('wrote', path.join(out, 'zingo-uri.cjs'), pkg.version, commit);
});
