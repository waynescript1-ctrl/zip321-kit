"""Check a wallet backup without revealing it: BIP 39 words, checksum, length, and the birthday height.

A Zcash wallet backup is a BIP 39 phrase (Zashi/Zodl, Zingo, YWallet, Unstoppable: 24 words; BIP 39 allows
12, 15, 18, 21 or 24) plus a *birthday height*, the block the wallet starts scanning from. A backup can fail
in three quiet ways: a word written wrong (not in the list, or a real word that breaks the checksum), two
words swapped, or a birthday that is later than the first payment the wallet received (that payment is then
never found) or later than the chain tip (the wallet waits forever).

What this module reports: how many words, which *positions* hold a word that is not in the list, whether
the checksum holds, which pairs of adjacent positions would make it hold if swapped, and what the birthday
means against the activation heights and the current tip. It never prints, logs or returns a word of the
phrase, the entropy or the seed; the report holds positions and counts only (``tests/test_recovery.py``
checks every output against the phrase).

What it does not do: derive keys or addresses (so it cannot tell that this phrase is the one of a given
wallet), or check a BIP 39 passphrase.

BIP 39: https://github.com/bitcoin/bips/blob/master/bip-0039.mediawiki ; the word list is vendored in
``zip321/_vendor/bip39_english.txt`` (see ``_vendor/NOTICE.md``).
"""

from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources

LENGTHS = (12, 15, 18, 21, 24)
# Sapling activation: the lowest birthday a Zcash light wallet accepts (zcash_protocol consensus parameters;
# lightwalletd's GetLightdInfo returns the same as sapling_activation_height). NU5 adds Orchard.
SAPLING = {"main": 419_200, "test": 280_000}
NU5 = {"main": 1_687_104, "test": 1_842_420}
BLOCKS_PER_DAY = 1152  # 75-second blocks


@lru_cache(maxsize=1)
def wordlist() -> tuple[str, ...]:
    text = resources.files("zip321").joinpath("_vendor/bip39_english.txt").read_text(encoding="ascii")
    words = tuple(text.split())
    assert len(words) == 2048
    return words


@lru_cache(maxsize=1)
def _index() -> dict[str, int]:
    return {w: i for i, w in enumerate(wordlist())}


def normalize(phrase: str) -> list[str]:
    """NFKD, lower case, split on any whitespace (BIP 39 normalizes with NFKD)."""
    return unicodedata.normalize("NFKD", phrase).lower().split()


def checksum_ok(indices: list[int]) -> bool:
    """The last ``n/3`` bits of the 11-bit word indices must be the first bits of sha256(entropy)."""
    n = len(indices)
    bits = 0
    for i in indices:
        bits = (bits << 11) | i
    cs_len = n * 11 // 33
    ent_len = n * 11 - cs_len
    entropy = (bits >> cs_len).to_bytes(ent_len // 8, "big")
    want = hashlib.sha256(entropy).digest()[0] >> (8 - cs_len)
    return (bits & ((1 << cs_len) - 1)) == want


def to_seed(words: list[str], passphrase: str = "") -> bytes:
    """BIP 39 seed (PBKDF2-HMAC-SHA512, 2048 rounds). For the tests against the official vectors only:
    the command never calls it, and nothing derived from the phrase is printed."""
    mnemonic = unicodedata.normalize("NFKD", " ".join(words)).encode("utf-8")
    salt = unicodedata.normalize("NFKD", "mnemonic" + passphrase).encode("utf-8")
    return hashlib.pbkdf2_hmac("sha512", mnemonic, salt, 2048)


@dataclass
class Check:
    status: str  # PASS FAIL WARN INFO
    what: str
    detail: str


@dataclass
class Result:
    checks: list[Check] = field(default_factory=list)

    def add(self, status: str, what: str, detail: str) -> None:
        self.checks.append(Check(status, what, detail))

    @property
    def ok(self) -> bool:
        return not any(c.status == "FAIL" for c in self.checks)

    def to_json(self) -> dict:
        return {"ok": self.ok, "checks": [c.__dict__ for c in self.checks]}

    def format(self) -> str:
        out = [f"  {c.status:4}  {c.what}: {c.detail}" for c in self.checks]
        out.append("PASS: the backup is well formed" if self.ok else "FAIL: fix the backup before relying on it")
        return "\n".join(out)


def check_phrase(phrase: str, res: Result | None = None) -> Result:
    res = res or Result()
    words = normalize(phrase)
    n = len(words)
    if n in LENGTHS:
        res.add("PASS", "length", f"{n} words" + ("" if n == 24 else
                f" (BIP 39 allows it; Zcash wallets write 24, check your wallet accepts {n})"))
    else:
        res.add("FAIL", "length", f"{n} words: BIP 39 has 12, 15, 18, 21 or 24")
    idx = _index()
    unknown = [i + 1 for i, w in enumerate(words) if w not in idx]
    if unknown:
        hint = []
        for pos in unknown:
            w = words[pos - 1]
            pre = [x for x in wordlist() if len(w) >= 4 and x.startswith(w[:4])]
            hint.append(f"{pos}" + (" (its first 4 letters fit one word: a spelling slip)" if len(pre) == 1 else ""))
        res.add("FAIL", "words", f"position(s) {', '.join(hint)} not in the BIP 39 English list")
    else:
        res.add("PASS", "words", f"all {n} in the BIP 39 English list")
    if unknown or n not in LENGTHS:
        res.add("WARN", "checksum", "not computed until every word is known and the length is valid")
        return res
    ints = [idx[w] for w in words]
    if checksum_ok(ints):
        res.add("PASS", "checksum", "valid (a wrong word passes this by chance about 1 time in "
                f"{2 ** (n // 3)})")
    else:
        swaps = []
        for i in range(n - 1):
            t = ints[:]
            t[i], t[i + 1] = t[i + 1], t[i]
            if checksum_ok(t):
                swaps.append(f"{i + 1}-{i + 2}")
        res.add("FAIL", "checksum", "invalid: a word is wrong or words are out of order"
                + (f"; swapping adjacent positions {', '.join(swaps)} would give a valid checksum" if swaps else ""))
    return res


def check_birthday(birthday: int | None, network: str, tip: int | None = None, first_rx: int | None = None,
                   res: Result | None = None) -> Result:
    res = res or Result()
    sap = SAPLING[network]
    if birthday is None:
        res.add("WARN", "birthday", f"none written down: the wallet scans from Sapling activation {sap}, "
                f"{'' if tip is None else f'{tip - sap} blocks, '}the slowest restore; write the height down with the words")
        return res
    if birthday < sap:
        res.add("FAIL", "birthday", f"{birthday} is before Sapling activation {sap} on {network}net: light wallets "
                "refuse or clamp it")
    else:
        res.add("PASS", "birthday", f"{birthday} is at or after Sapling activation {sap}"
                + ("" if birthday >= NU5[network] else f" (before NU5 {NU5[network]}: no Orchard funds can predate it)"))
    if tip is not None:
        if birthday > tip:
            res.add("FAIL", "birthday vs tip", f"{birthday} is {birthday - tip} blocks after the current tip {tip}: "
                    "a restore finds nothing until the chain gets there; wrong network or a typo")
        else:
            days = (tip - birthday) / BLOCKS_PER_DAY
            res.add("PASS", "birthday vs tip", f"{tip - birthday} blocks before the tip {tip} (about {days:.0f} days "
                    "of blocks to scan)")
    if first_rx is not None:
        if birthday > first_rx:
            res.add("FAIL", "birthday vs first payment", f"the first payment is at block {first_rx}, {birthday - first_rx} "
                    "blocks before the birthday: a restore with this birthday never sees it")
        else:
            res.add("PASS", "birthday vs first payment", f"the first payment at {first_rx} is after the birthday")
    return res


__all__ = ["LENGTHS", "NU5", "SAPLING", "Result", "check_birthday", "check_phrase", "checksum_ok", "normalize",
           "to_seed", "wordlist"]
