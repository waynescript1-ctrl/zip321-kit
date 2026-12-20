# Monitoring public light-client servers

A wallet that syncs from a lightwalletd server that has fallen behind shows an old balance and old
incoming payments, with no error. `python -m zip321 monitor` checks the public servers wallets use
and says which ones are down, on the wrong chain, or behind the others.

```
python -m zip321 monitor                       # the default servers, both networks
python -m zip321 monitor --network main --max-lag 5
python -m zip321 monitor --endpoint testnet.zec.rocks:443:test --json
python -m zip321 monitor --watch 60            # every 60 s until Ctrl+C; with --json one line per run
python -m zip321 monitor --lang kk             # the table in Kazakh (or ru); JSON stays English
python -m zip321 monitor --consensus           # same block hash on every server and operator? (below)
```

## What it does

* One gRPC call per endpoint, `cash.z.wallet.sdk.rpc.CompactTxStreamer/GetLightdInfo`, with an
  empty request. Read-only: no keys, no addresses, no wallet, nothing sent but the call.
* From the reply: chain name, block height, the backing node's estimated height, vendor, version.
  The tool also records the round-trip time.
* Per network, the highest height seen on a healthy endpoint is the reference. An endpoint is a
  **problem** if it does not answer (`DOWN`), answers for another chain, or is more than `--max-lag`
  blocks (default 3) behind that reference.
* Exit code: 0 all healthy, 1 any problem, 2 a malformed `--endpoint`. Suitable for cron or a CI
  health job.
* Endpoints are checked in parallel. Default timeout 10 s per endpoint (`--timeout`).

No third-party package: the call goes over a small HTTP/2 client on the Python standard library
(TLS with ALPN `h2`, one stream; the request header block is HPACK literals; only DATA frames of the
reply are read, the protobuf is decoded by hand). Code: [zip321/monitor.py](../zip321/monitor.py).

## Default endpoints

Servers that answered on 2026-12-20:

| Endpoint | Network |
|---|---|
| zec.rocks:443 | main |
| na.zec.rocks:443 | main |
| eu.zec.rocks:443 | main |
| ap.zec.rocks:443 | main |
| sa.zec.rocks:443 | main |
| zcash.mysideoftheweb.com:9067 | main |
| eu.zec.stardust.rest:443 | main |
| us.zec.stardust.rest:443 | main |
| testnet.zec.rocks:443 | test |

Checked the same day and left out of the defaults: `mainnet.lightwalletd.com`,
`lwd1.zcash-infra.com`, `lwd2.zcash-infra.com`, `lightwalletd.electriccoin.co`,
`lightwalletd.testnet.electriccoin.co` (no DNS record), `testnet.lightwalletd.com:9067` (timeout),
`zaino.unsafe.zec.rocks:443` (HTTP/2 reply `no available server`, not gRPC). Any server can be
checked with `--endpoint HOST[:PORT[:main|test|regtest]]`; `plain://` in front turns TLS off (a
local lightwalletd or Zaino on regtest).

## Live run

[docs/runs/monitor-2026-12-20.txt](runs/monitor-2026-12-20.txt). The zec.rocks servers were within
1 block of each other. `zcash.mysideoftheweb.com:9067` (LightWalletD v0.6.3) answered with height
3684999, 10708 blocks (about 9 days) behind them, in two runs 30 s apart; in an earlier run it
timed out. A wallet configured with that server would sync to a 9-day-old chain tip.

## Consensus across operators (`--consensus`)

Height alone does not show a server that serves another branch (a fork it did not leave, or a chain
someone fed it) or one that stopped passing new blocks on. `--consensus` asks each server two read-only
questions, `GetLatestBlock` and `GetBlock` at one common height, and compares the block hashes:

```
python -m zip321 monitor --consensus
python -m zip321 monitor --consensus --explorer "main=https://api.mainnet.cipherscan.app/api/block/{height}" \
                                     --explorer "test=https://api.testnet.cipherscan.app/api/block/{height}"
```

* The compared height is the lowest tip among the servers within `--max-lag` of the highest, minus
  `--depth` (default 2), so a block that one server has just seen is not compared yet.
* Servers are grouped by **operator**, the registrable domain (`na.zec.rocks` and `eu.zec.rocks` are one
  operator). Agreement among mirrors of one operator is not independent; the report counts independent
  sources and fails if fewer than two answered.
* `--explorer NET=URL` adds a source that is not lightwalletd: any URL template with `{height}` that
  returns JSON with a `hash` field (the cipherscan API does).
* A server more than `--max-lag` behind is reported as stalled or withholding blocks; the tool then asks
  an up-to-date server for the block at the lagging server's tip and says whether it is the same chain,
  only behind, or another branch.
* Exit 1 on a different hash, a stalled or down server, or a single source. `--json` and `--watch`
  work as above.

Live run: [docs/runs/consensus-2026-12-20.txt](runs/consensus-2026-12-20.txt). Mainnet: zec.rocks (five
servers), stardust.rest (two) and the cipherscan explorer gave the same hash at block 3695878;
`zcash.mysideoftheweb.com` is 10882 blocks behind and its tip block is the one zec.rocks has at that
height, so it is on the same chain, only stalled. Testnet: one lightwalletd operator answers
(testnet.zec.rocks); with the explorer as second source the hashes agree, without it the check reports
no independent confirmation.

Mainnet, read-only, a second time and for transactions:
[docs/runs/consensus-mainnet-2026-12-20.txt](runs/consensus-mainnet-2026-12-20.txt). Of the eight default
mainnet endpoints, 7 of 8 gave one hash at block 3696269, from 2 lightwalletd operators (zec.rocks, stardust.rest),
3 sources with the explorer; the eighth is the stalled `zcash.mysideoftheweb.com`. Seven other mainnet hosts that
wallets used to list did not answer (no DNS or timeout).

`--consensus --txid TXID` asks every server for one transaction (`GetTransaction`, the lookup refund-check uses) and
compares the raw bytes (SHA-256) and the mined height: "N of M endpoints agree". A server that does not have a
transaction the others have, returns other bytes or another height is a problem (exit 1); fewer than two operators
is no independent confirmation. On mainnet: a recent shielded transaction 7 of 8 (2 operators; the stalled server
does not have it), an older one 8 of 8 (3 operators).

What this is and is not, for decentralization: it measures how many independent operators serve the
chain and whether they agree. It does not add one: no node or lightwalletd was deployed for this
repository (in Kazakhstan or elsewhere). The operator grouping is by domain name; two domains run by one
party count as two.

## Limits

* The reference height is the highest among the endpoints checked, not a node of your own. If every
  server is behind by the same amount the tool will not see it; add your own node with `--endpoint`.
* Without `--consensus` it checks reachability and height only. With it, block hashes at one height;
  it does not validate block contents or proof of work.
* Response headers and trailers are not decoded (HPACK Huffman is not implemented), so a gRPC
  error status shows as "reply is not a gRPC message" or an empty reply, not as its code.

Tests (fakes, no outside network): [tests/test_monitor.py](../tests/test_monitor.py), including
a full call over a socket to a fake server on 127.0.0.1, and [tests/test_consensus.py](../tests/test_consensus.py)
(agreement, a fork, a lagging server on the same chain and on another branch, a single operator, an
explorer as second source).
