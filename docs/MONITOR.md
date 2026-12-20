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

## Limits

* The reference height is the highest among the endpoints checked, not a node of your own. If every
  server is behind by the same amount the tool will not see it; add your own node with `--endpoint`.
* It checks reachability and height only. It does not fetch blocks or check that their contents
  are correct.
* Response headers and trailers are not decoded (HPACK Huffman is not implemented), so a gRPC
  error status shows as "reply is not a gRPC message" or an empty reply, not as its code.

Tests (fakes, no outside network): [tests/test_monitor.py](../tests/test_monitor.py), including
a full call over a socket to a fake server on 127.0.0.1.
