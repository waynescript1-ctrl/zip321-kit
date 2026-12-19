# Vendored code

`qrcodegen.py` - QR Code generator library (Python) by Project Nayuki,
https://www.nayuki.io/page/qr-code-generator-library , MIT License (the full
license text is in the header of the file). Copied unmodified from
https://github.com/nayuki/QR-Code-generator (master, python/qrcodegen.py).

The web page uses the JavaScript build of the same library
(`web/qrcodegen.js`, tag v1.4.0, unmodified, MIT License in its header), and
`tests/test_web_js.py` checks that both produce identical QR matrices.

`bip39_english.txt` - the BIP 39 English word list (2048 words), copied unmodified from
https://github.com/bitcoin/bips/blob/master/bip-0039/english.txt (SHA-256
`2f5eed53a4727b4bf8880d8f3f199efc90e58503646d9ff8eff3a2ed3b24dbda`; BIP 39 is licensed
under the 2-clause BSD license). `zip321/guard.py` uses it to find seed phrases in memos;
`tests/test_guard.py` checks the hash.
