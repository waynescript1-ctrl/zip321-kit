# Fail the build when the checkout link or QR asks for the wrong amount

A shop's checkout page shows a `zcash:` link and its QR. A template change, a currency
conversion bug or a swapped image can make them ask for a different amount or address than
the order. `check-invoice` compares the link with the invoice you expect and exits 1 on any
difference, so CI stops the release.

You need two files in the shop's repository, produced by the build or committed as fixtures:

- the link the checkout renders, one line (example: [`ci-example/checkout-link.txt`](ci-example/checkout-link.txt));
- the invoice it must match (example: [`invoice-example.json`](invoice-example.json), format in `zip321/invoice.py`);
- the QR image the page serves, if it is a file (example: [`ci-example/checkout-qr.png`](ci-example/checkout-qr.png)).

## The check (any shell)

```sh
LINK="$(cat docs/ci-example/checkout-link.txt)"
python -m zip321 check-invoice "$LINK" --invoice docs/invoice-example.json
python -m zip321 qr "$LINK" --png expected-qr.png
cmp expected-qr.png docs/ci-example/checkout-qr.png
```

`check-invoice` exits 0 when every payment matches (address byte for byte, amount, memo),
1 when anything differs or the link is invalid, 2 when the invoice file is unusable. The QR
step rebuilds the image from the verified link and compares bytes: the kit's PNG writer is
deterministic, so this works when the page's QR was made by `python -m zip321 qr` or `make`.
If another generator draws the QR, decode it instead (for example `zbarimg -q --raw qr.png`)
and pass the decoded text to `check-invoice`.

With the example files: the link asks 1 ZEC to `tmEZhb…FwovpU` and the invoice lists the same,
so the check passes. Change `amount=1` to `amount=10` in the link and it fails:

```
✗ DOES NOT MATCH the invoice — do not pay
  ✗ Line 1: the invoice asks 1 ZEC to tmEZhbWHTpdK…FwovpU, the link asks 10 ZEC.
    ↳ Line 1: looks like a misplaced decimal point: 10 ZEC instead of 1 ZEC, 10× more. Count the zeros before paying.
```

## GitHub Actions

`.github/workflows/checkout-qr.yml` in the shop's repository:

```yaml
name: checkout-qr
on: [push, pull_request]
jobs:
  checkout-qr:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: python -m pip install "git+https://github.com/waynescript1-ctrl/zip321-kit"
      - name: link and QR match the invoice
        run: |
          LINK="$(cat docs/ci-example/checkout-link.txt)"
          python -m zip321 check-invoice "$LINK" --invoice docs/invoice-example.json
          python -m zip321 qr "$LINK" --png expected-qr.png
          cmp expected-qr.png docs/ci-example/checkout-qr.png
```

Replace the two paths with the files your build writes. The package has no dependencies, so
the step takes a few seconds.

## pre-commit

`.pre-commit-config.yaml`, for a repository where the package is installed:

```yaml
repos:
  - repo: local
    hooks:
      - id: checkout-link-matches-invoice
        name: checkout link matches the invoice
        language: system
        pass_filenames: false
        files: ^docs/(ci-example/checkout-link\.txt|invoice-example\.json)$
        entry: sh -c 'python -m zip321 check-invoice "$(cat docs/ci-example/checkout-link.txt)" --invoice docs/invoice-example.json'
```

### Keep keys out of the repository: `keyscan`

`python -m zip321 keyscan [PATH] [--history]` exits 1 when the tree (and, with `--history`, any blob
reachable in git history) holds a BIP 39 seed phrase with a valid checksum, a Sapling spending key or a
Unified/Sapling viewing key with a valid Bech32/Bech32m checksum, an `xprv`/WIF/Sprout key with a valid
Base58Check checksum, any of these wrapped in base64 or hex, or a wallet file by name (`wallet.dat`,
`zecwallet-light-wallet.dat`, `zingo-wallet.dat` ...). It never prints a key: only file, line, commit, kind
and a fingerprint `first 6 characters:sha256[:12]`. Fixtures you keep on purpose go in
`.zip321-keyscan-allow`, one fingerprint per line.

```yaml
repos:
  - repo: local
    hooks:
      - id: zcash-keyscan
        name: no Zcash seed phrases or keys
        language: system
        pass_filenames: false
        entry: python -m zip321 keyscan .
```

In CI, scan the whole history once per push (a deleted key is still in every clone):

```sh
git fetch --unshallow || true
python -m zip321 keyscan . --history
```

`tests/test_ci_doc.py` runs the commands above on the example files, the passing case and the
10 ZEC case, so this page does not drift from the command line.

#### Annotate the pull request lines: `--format github` and `--format sarif`

`--format github` prints one GitHub Actions workflow command per finding,
`::error file=PATH,line=N,title=zip321 keyscan::KIND FINGERPRINT`, so the run fails and the line shows the
finding in the pull request diff (a finding only in history names its commit). `--format sarif` prints SARIF 2.1.0
for code scanning. Neither ever holds the key. When PATH is not the repository root, `--path-prefix DIR` makes the
paths repository-relative.

```yaml
# .github/workflows/keyscan.yml
name: keyscan
on: [push, pull_request]
permissions:
  contents: read
  security-events: write   # only for the SARIF upload
jobs:
  keyscan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0          # the whole history: a deleted key is still in every clone
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install "git+https://github.com/waynescript1-ctrl/zip321-kit.git"
      - name: Zcash keys in the tree and history (annotates PR lines)
        run: python -m zip321 keyscan . --history --format github
      - name: Same findings as SARIF for the Security tab
        if: always()
        run: python -m zip321 keyscan . --history --format sarif > keyscan.sarif || true
      - uses: github/codeql-action/upload-sarif@v3
        if: always()
        with:
          sarif_file: keyscan.sarif
```

How well the detectors hold up on generated leaks and look-alikes: `python -m zip321 keyscan-bench`
([docs/runs/keyscan-bench-2026-12-20.txt](runs/keyscan-bench-2026-12-20.txt)).

#### For AI coding agents: the `keyscan` MCP tool

`python -m zip321 mcp --keyscan-root .` serves a `keyscan` tool over MCP stdio (standard library only). The agent
passes `{"path": "src/"}`, `{"text": "..."}` (a snippet or diff before it pastes or commits it) or
`{"history": true}`, and gets `CLEAN` or `LEAKS` with file, line, kind and fingerprint, never the key. Paths
outside `--keyscan-root` are refused. Host configuration (Claude Code, Cursor and other MCP clients):

```json
{"mcpServers": {"zcash-keyscan": {"command": "python", "args": ["-m", "zip321", "mcp", "--keyscan-root", "."]}}}
```

`tests/test_keyscan_bench.py` drives it over stdio.
