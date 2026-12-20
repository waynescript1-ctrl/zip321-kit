"""``python -m zip321 keyscan-bench``: how many generated Zcash leaks ``keyscan`` finds, and how many look-alikes it flags.

Every case is generated from a fixed seed (default 20261220), so two runs give the same cases and the same numbers.
Leaks are real, valid encodings made by this package's own encoders from random bytes (mainnet and testnet
prefixes; no key here ever held funds): BIP 39 seed phrases of 12/15/18/21/24 words in many layouts, Sapling
spending keys, Unified and Sapling viewing keys, ``xprv``/``tprv``, WIF, Sprout spending keys, the same wrapped in
base64 or hex, wallet files by name, and keys committed and then deleted (found only in git history).
Look-alikes are things that must not be flagged: the same keys with one character changed (broken checksum),
list-word phrases whose BIP 39 checksum fails, prose, public addresses and payment links, txids and hashes.

Each case is written to its own temporary directory and scanned there; nothing generated is written to the
repository and the report holds only kinds and fingerprints. If ``gitleaks`` or ``trufflehog`` is already on
PATH it runs on the same directories (nothing is downloaded).
"""

from __future__ import annotations

import base64
import hashlib
import json
import random
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .address import encode_sapling, encode_tex, encode_transparent, encode_unified
from .encoding import B58_ALPHABET, BECH32_CHARSET, EncodingError, base58check_decode, base58check_encode, bech32_decode, bech32_encode
from .keyscan import WALLET_NAMES, _vendor_words, keyscan

DEFAULT_SEED = 20261220


@dataclass
class Case:
    id: str
    category: str  # the key kind (positives) or the look-alike class (negatives)
    layout: str
    leak: bool
    files: dict[str, bytes]
    history: bool = False  # the file is committed, then deleted: only git history holds it
    found: list[dict] = field(default_factory=list)


# ---------------------------------------------------------------- generators


def mnemonic(rng: random.Random, n: int) -> list[str]:
    words = _vendor_words()
    ent = rng.randbytes(n * 4 // 3)
    cs = n // 3
    bits = "".join(f"{b:08b}" for b in ent) + f"{hashlib.sha256(ent).digest()[0]:08b}"[:cs]
    return [words[int(bits[i * 11:(i + 1) * 11], 2)] for i in range(n)]


def bip39_window(tokens: list[str]) -> bool:
    """Ground truth, written apart from the scanner: does any 12/15/18/21/24-word window of ``tokens`` pass BIP 39?"""
    index = {w: i for i, w in enumerate(_vendor_words())}
    for i in range(len(tokens)):
        for n in (12, 15, 18, 21, 24):
            w = tokens[i:i + n]
            if len(w) < n or not all(x in index for x in w):
                continue
            value = 0
            for x in w:
                value = (value << 11) | index[x]
            cs = n // 3
            ent = (value >> cs).to_bytes(n * 4 // 3, "big")
            if hashlib.sha256(ent).digest()[0] >> (8 - cs) == value & ((1 << cs) - 1):
                return True
    return False


def _tokens(body: bytes) -> list[str]:
    import re

    return [t.lower() for t in re.findall(r"[A-Za-z]+", body.decode("utf-8", "replace"))]


def broken_mnemonic(rng: random.Random, n: int, layout: str) -> tuple[str, bytes]:
    """``n`` list words, placed in ``layout``, such that no window of the file's words passes the BIP 39 checksum."""
    words = _vendor_words()
    while True:
        w = mnemonic(rng, n)
        w[-1] = words[(words.index(w[-1]) + 1 + rng.randrange(15)) % 2048]
        name, body = _place_seed(w, layout)
        if not bip39_window(_tokens(body)):
            return name, body


def _xprv(rng: random.Random, net: str) -> str:
    version = bytes.fromhex("0488ade4" if net == "main" else "04358394")
    depth = rng.randrange(0, 4)
    body = (version + bytes([depth]) + (rng.randbytes(4) if depth else bytes(4)) + rng.randbytes(4) + rng.randbytes(32)
            + b"\x00" + rng.randbytes(32))
    return base58check_encode(body)


def _wif(rng: random.Random, net: str, compressed: bool) -> str:
    return base58check_encode((b"\x80" if net == "main" else b"\xef") + rng.randbytes(32) + (b"\x01" if compressed else b""))


def _sprout(rng: random.Random, net: str) -> str:
    a_sk = bytearray(rng.randbytes(32))
    a_sk[0] &= 0x0F  # a_sk is 252 bits
    return base58check_encode((b"\xab\x36" if net == "main" else b"\xac\x08") + bytes(a_sk))


def _ufvk(rng: random.Random, net: str) -> str:
    return encode_unified("uview" if net == "main" else "uviewtest", {2: rng.randbytes(128), 3: rng.randbytes(96)})


def _uivk(rng: random.Random, net: str) -> str:
    return encode_unified("uivk" if net == "main" else "uivktest", {2: rng.randbytes(64), 3: rng.randbytes(64)})


KEYS = {  # kind -> (generator(rng, net), layouts)
    "Sapling extended spending key": (lambda r, n: bech32_encode(f"secret-extended-key-{n}", r.randbytes(169)),
                                      ("plain", "env", "json", "base64", "hex")),
    "Sapling spending key": (lambda r, n: bech32_encode(f"secret-spending-key-{n}", r.randbytes(32)), ("plain", "yaml")),
    "Unified full viewing key": (_ufvk, ("plain", "json", "base64")),
    "Unified incoming viewing key": (_uivk, ("plain", "yaml")),
    "Sapling extended full viewing key": (
        lambda r, n: bech32_encode("zxviews" if n == "main" else "zxviewtestsapling", r.randbytes(169)), ("plain", "toml")),
    "Sapling incoming viewing key": (
        lambda r, n: bech32_encode("zivks" if n == "main" else "zivktestsapling", r.randbytes(32)), ("plain", "comment")),
    "BIP 32 extended private key": (_xprv, ("plain", "env", "json", "base64", "hex")),
    "transparent private key (WIF)": (lambda r, n: _wif(r, n, True), ("plain", "env", "base64")),
    "transparent private key (WIF, uncompressed)": (lambda r, n: _wif(r, n, False), ("plain", "env", "base64")),
    "Sprout spending key": (_sprout, ("plain", "env", "yaml")),
}


def _place(secret: str, layout: str, rng: random.Random) -> tuple[str, bytes]:
    """(file name, contents) holding ``secret`` in ``layout``."""
    if layout == "plain":
        return "notes.txt", f"keep this safe\n{secret}\n".encode()
    if layout == "env":
        return ".env", f"NODE_URL=https://zec.rocks:443\nWALLET_KEY={secret}\n".encode()
    if layout == "json":
        return "config.json", json.dumps({"network": "main", "wallet": {"key": secret}}, indent=2).encode()
    if layout == "yaml":
        return "wallet.yml", f"wallet:\n  birthday: 2500000\n  key: \"{secret}\"\n".encode()
    if layout == "toml":
        return "settings.toml", f"[wallet]\nkey = '{secret}'\n".encode()
    if layout == "comment":
        return "pay.py", f"# test with {secret}\ndef pay():\n    pass\n".encode()
    if layout == "base64":
        return "deploy.env", f"WALLET_B64={base64.b64encode(secret.encode()).decode()}\n".encode()
    if layout == "hex":
        return "secrets.cfg", f"wallet_hex = {secret.encode().hex()}\n".encode()
    raise ValueError(layout)


SEED_LAYOUTS = ("plain", "lines", "json", "yaml", "env", "comment", "base64", "hex")


def _place_seed(words: list[str], layout: str) -> tuple[str, bytes]:
    phrase = " ".join(words)
    if layout == "lines":  # one word per line, numbered, as people write a backup down
        return "backup.md", ("# backup\n" + "".join(f"{i + 1}. {w}\n" for i, w in enumerate(words))).encode()
    if layout == "json":
        return "seed.json", json.dumps({"mnemonic": words}).encode()
    if layout == "yaml":
        return "seed.yaml", ("mnemonic:\n" + "".join(f"  - {w}\n" for w in words)).encode()
    if layout == "env":
        return ".env", f'SEED_PHRASE="{phrase}"\n'.encode()
    if layout == "comment":
        return "wallet_test.go", f"package wallet\n\n// seed for local testing: {phrase}\nfunc TestX() {{}}\n".encode()
    return _place(phrase, layout, random.Random(0))


def _flip(s: str, pos: int, alphabet: str, rng: random.Random) -> str:
    new = rng.choice([x for x in alphabet if x != s[pos]])
    return s[:pos] + new + s[pos + 1:]


def _is_valid(s: str, base58: bool) -> bool:
    try:
        base58check_decode(s) if base58 else bech32_decode(s)
        return True
    except EncodingError:
        return False


PROSE = (
    "Please check the river bridge before winter, the road near the old mill is closed after the storm.",
    "We will build a simple garden with fresh fruit, a small table and two chairs for the family.",
    "The team found a hidden bug in the parser: it would accept a negative amount and a second address.",
    "Our office will move to a new building next month; bring your laptop, badge and charger.",
    "To pay, scan the code, confirm the amount and the memo, then wait for one confirmation.",
    "Never share your seed phrase or spending key with anyone, not even support staff.",
    "The museum opens at ten, the ticket price is twelve dollars and children enter free.",
    "Add salt, sugar, lemon and fresh basil to the sauce, then cook it slowly for one hour.",
    "Wallet backup checklist: write the words on paper, store them offline, test a restore.",
    "During the winter the village market sells apple juice, cheese, bread and warm soup.",
)
LISTWORD_PROSE = (  # long runs of BIP 39 list words, as found in real text, with no valid checksum window
    "true true true true true false false false false true true true and none",
    "north south east west north south east west north south east west",
    "monday tuesday wednesday thursday friday saturday sunday monday tuesday wednesday",
    "zero one two three four five six seven eight nine ten eleven twelve",
    "red orange yellow green blue purple pink black white gray brown silver gold",
)


def build_cases(seed: int = DEFAULT_SEED) -> list[Case]:
    rng = random.Random(seed)
    cases: list[Case] = []

    def add(category: str, layout: str, leak: bool, files: dict[str, bytes], history: bool = False):
        cases.append(Case(f"{'leak' if leak else 'neg'}-{len(cases) + 1:03d}", category, layout, leak, files, history))

    # --- leaks
    for n in (12, 15, 18, 21, 24):
        for layout in SEED_LAYOUTS:
            name, body = _place_seed(mnemonic(rng, n), layout)
            add(f"seed phrase ({n} words)", layout, True, {name: body})
    for kind, (gen, layouts) in KEYS.items():
        for net in ("main", "test"):
            for layout in layouts:
                name, body = _place(gen(rng, net), layout, rng)
                add(kind, f"{layout}, {net}net", True, {name: body})
    for name in sorted(WALLET_NAMES):
        add("wallet file", name, True, {f"backups/{name}": b"\x00\x01SQLite format 3\x00" + rng.randbytes(64)})
    for kind, secret in (("Sapling extended spending key", bech32_encode("secret-extended-key-main", rng.randbytes(169))),
                         ("seed phrase (24 words)", " ".join(mnemonic(rng, 24))),
                         ("transparent private key (WIF)", _wif(rng, "main", True)),
                         ("BIP 32 extended private key", _xprv(rng, "test"))):
        name, body = _place(secret, "env", rng)
        add(kind, "committed then deleted", True, {name: body}, history=True)

    # --- look-alikes: one character changed (each verified to fail its checksum)
    for kind, (gen, _) in KEYS.items():
        base58 = not kind.startswith(("Sapling", "Unified"))
        for net in ("main", "test"):
            for where in ("last", "middle"):
                s = gen(rng, net)
                while True:
                    if base58:
                        pos = len(s) - 1 if where == "last" else len(s) // 2
                        bad = _flip(s, pos, B58_ALPHABET, rng)
                    else:
                        pos = len(s) - 1 if where == "last" else (s.rfind("1") + len(s)) // 2
                        bad = _flip(s, pos, BECH32_CHARSET, rng)
                    if not _is_valid(bad, base58):
                        break
                name, body = _place(bad, "env", rng)
                add(f"broken checksum: {kind}", f"{where} character, {net}net", False, {name: body})
    for n in (12, 15, 18, 21, 24):
        for layout in ("plain", "lines"):
            name, body = broken_mnemonic(rng, n, layout)
            add(f"broken checksum: seed phrase ({n} words)", layout, False, {name: body})
    for i, text in enumerate(PROSE):
        add("prose", f"sentence {i + 1}", False, {"README.md": f"{text}\n".encode()})
    for i, text in enumerate(LISTWORD_PROSE):
        add("list-word prose", f"run {i + 1}", False, {"words.txt": f"{text}\n".encode()})
    for i in range(10):  # the same sentences joined into paragraphs
        add("prose", f"paragraph {i + 1}", False, {"doc.md": " ".join(rng.sample(PROSE, 4)).encode()})
    # public addresses and payment links
    for net in ("main", "test"):
        t = encode_transparent("p2pkh", net, rng.randbytes(20))
        ts = encode_transparent("p2sh", net, rng.randbytes(20))
        z = encode_sapling(net, rng.randbytes(43))
        tex = encode_tex(net, rng.randbytes(20))
        u = encode_unified("u" if net == "main" else "utest", {0: rng.randbytes(20), 2: rng.randbytes(43), 3: rng.randbytes(43)})
        for label, addr in (("transparent P2PKH", t), ("transparent P2SH", ts), ("Sapling", z), ("TEX", tex), ("unified", u)):
            add("public address", f"{label}, {net}net", False, {"PAYMENTS.md": f"Donations: {addr}\n".encode()})
        add("payment link", f"{net}net", False, {"invoice.txt": f"zcash:{z}?amount=1.5&memo=VGhhbmtz\n".encode()})
        add("payment link", f"{net}net, unified", False, {"invoice.txt": f"zcash:{u}?amount=0.01\n".encode()})
    for i in range(10):
        add("txid", f"txid {i + 1}", False, {"txs.log": f"broadcast {rng.randbytes(32).hex()} ok\n".encode()})
    for i in range(5):
        data = rng.randbytes(64)
        add("hash", f"sha256 hex {i + 1}", False, {"SHA256SUMS": f"{hashlib.sha256(data).hexdigest()}  zip321.whl\n".encode()})
        add("hash", f"sha512 base64 {i + 1}", False,
            {"package-lock.json": json.dumps({"integrity": "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()}).encode()})
        add("hash", f"git commit {i + 1}", False, {"CHANGELOG.md": f"fixed in {hashlib.sha1(data).hexdigest()}\n".encode()})
        add("hash", f"base58 random 51 {i + 1}", False,
            {"ids.txt": ("".join(rng.choice(B58_ALPHABET) for _ in range(51)) + "\n").encode()})
    return cases


# ---------------------------------------------------------------- running


def _write(case: Case, d: Path) -> None:
    for name, body in case.files.items():
        f = d / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(body)


def _git(d: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(d), "-c", "user.name=bench", "-c", "user.email=bench@example.org",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def _prepare(case: Case, d: Path) -> bool:
    """Write the case into ``d``; for a history case commit it and delete it. False if git is missing."""
    d.mkdir(parents=True)
    if not case.history:
        _write(case, d)
        return True
    if shutil.which("git") is None:
        return False
    _git(d, "init", "-q")
    (d / "README.md").write_text("app\n", encoding="utf-8")
    _write(case, d)
    _git(d, "add", "-A")
    _git(d, "commit", "-q", "-m", "add config")
    for name in case.files:
        _git(d, "rm", "-q", name)
    _git(d, "commit", "-q", "-m", "remove config")
    return True


def _other_tools() -> dict[str, list[str]]:
    """Command lines for other secret scanners already on PATH (``{}`` placeholder: the case directory)."""
    tools = {}
    if shutil.which("gitleaks"):
        tools["gitleaks"] = ["gitleaks", "dir", "{}", "--no-banner", "--exit-code", "1", "--log-level", "error"]
    if shutil.which("trufflehog"):
        tools["trufflehog"] = ["trufflehog", "filesystem", "{}", "--json", "--no-update", "--fail"]
    return tools


def _other_finds(cmd: list[str], d: Path, history: bool) -> bool:
    if history and cmd[0] == "gitleaks":
        cmd = ["gitleaks", "git", "{}", "--no-banner", "--exit-code", "1", "--log-level", "error"]
    elif history and cmd[0] == "trufflehog":
        cmd = ["trufflehog", "git", f"file://{d.as_posix()}", "--json", "--no-update", "--fail"]
    r = subprocess.run([c.replace("{}", str(d)) for c in cmd], capture_output=True, text=True, timeout=120)
    return r.returncode not in (0,)


def run_bench(seed: int = DEFAULT_SEED) -> dict:
    cases = build_cases(seed)
    others = _other_tools()
    other_hits: dict[str, dict[str, bool]] = {t: {} for t in others}
    skipped = []
    with tempfile.TemporaryDirectory(prefix="zip321-keyscan-bench-") as tmp:
        tree = Path(tmp) / "tree"  # every working-tree case in its own subdirectory, scanned in one pass
        tree.mkdir()
        for case in cases:
            if not _prepare(case, (Path(tmp) / case.id) if case.history else (tree / case.id)):
                skipped.append(case.id)
        by_case: dict[str, list] = {}
        hits, _ = keyscan(str(tree))
        for h in hits:
            by_case.setdefault(h.path.split("/", 1)[0], []).append(h)
        for case in cases:
            if case.id in skipped:
                continue
            d = (Path(tmp) / case.id) if case.history else (tree / case.id)
            found = keyscan(str(d), history=True)[0] if case.history else by_case.get(case.id, [])
            case.found = [{"path": h.path.split("/", 1)[-1] if not case.history else h.path, "line": h.line, "kind": h.kind,
                           "fingerprint": h.fingerprint, **({"in_history": True} if h.commit else {})} for h in found]
            for tool, cmd in others.items():
                other_hits[tool][case.id] = _other_finds(cmd, d, case.history)
    return _report(seed, cases, skipped, others, other_hits)


def _report(seed: int, cases: list[Case], skipped: list[str], others: dict, other_hits: dict) -> dict:
    ran = [c for c in cases if c.id not in skipped]
    leaks = [c for c in ran if c.leak]
    negs = [c for c in ran if not c.leak]
    missed = [c for c in leaks if not c.found]
    fps = [c for c in negs if c.found]

    def by_category(items: list[Case]) -> dict[str, list[int]]:
        out: dict[str, list[int]] = {}
        for c in items:
            k = c.category.split(" (")[0] if c.category.startswith("seed phrase") else c.category
            k = "broken checksum: seed phrase" if k.startswith("broken checksum: seed phrase") else k
            row = out.setdefault(k, [0, 0])
            row[0] += bool(c.found)
            row[1] += 1
        return out

    tools = {}
    for tool in others:
        tools[tool] = {
            "found": sum(other_hits[tool].get(c.id, False) for c in leaks),
            "false_positives": sum(other_hits[tool].get(c.id, False) for c in negs),
            "by_category": {k: [sum(other_hits[tool].get(c.id, False) for c in leaks + negs if _cat(c) == k),
                                sum(_cat(c) == k for c in leaks + negs)] for k in sorted({_cat(c) for c in leaks + negs})},
        }
    report = {
        "seed": seed,
        "cases": len(ran),
        "skipped_no_git": skipped,
        "keyscan": {
            "leaks": len(leaks), "found": len(leaks) - len(missed), "missed": len(missed),
            "negatives": len(negs), "false_positives": len(fps),
            "missed_cases": [{"id": c.id, "category": c.category, "layout": c.layout} for c in missed],
            "false_positive_cases": [{"id": c.id, "category": c.category, "layout": c.layout,
                                      "kinds": sorted({f["kind"] for f in c.found})} for c in fps],
            "leaks_by_category": by_category(leaks),
            "negatives_by_category": by_category(negs),
        },
        "other_scanners": tools or "none installed: neither gitleaks nor trufflehog is on PATH, so none was run (nothing is downloaded)",
        "detail": [{"id": c.id, "category": c.category, "layout": c.layout, "leak": c.leak, "history": c.history,
                    "files": sorted(c.files), "found": c.found,
                    **({t: other_hits[t].get(c.id) for t in others})} for c in ran],
    }
    report["text"] = _text(report)
    return report


def _cat(c: Case) -> str:
    return ("leak: " if c.leak else "look-alike: ") + c.category


def _text(r: dict) -> str:
    k = r["keyscan"]
    lines = [
        f"zip321 keyscan-bench, seed {r['seed']}: {r['cases']} generated cases",
        f"keyscan: {k['found']}/{k['leaks']} leaks found, {k['false_positives']}/{k['negatives']} look-alikes flagged (false positives)",
        "",
        "leaks by kind (found/total):",
    ]
    lines += [f"  {cat}: {a}/{b}" for cat, (a, b) in k["leaks_by_category"].items()]
    lines += ["", "look-alikes by class (flagged/total):"]
    lines += [f"  {cat}: {a}/{b}" for cat, (a, b) in k["negatives_by_category"].items()]
    if k["missed_cases"]:
        lines += ["", "missed:"] + [f"  {m['id']} {m['category']} ({m['layout']})" for m in k["missed_cases"]]
    if k["false_positive_cases"]:
        lines += ["", "false positives:"] + [f"  {m['id']} {m['category']} ({m['layout']}): {', '.join(m['kinds'])}"
                                             for m in k["false_positive_cases"]]
    lines.append("")
    if isinstance(r["other_scanners"], str):
        lines.append(f"other scanners: {r['other_scanners']}")
    else:
        for tool, t in r["other_scanners"].items():
            lines.append(f"{tool} (default rules, same directories): {t['found']}/{k['leaks']} leaks found, "
                         f"{t['false_positives']}/{k['negatives']} look-alikes flagged")
    if r["skipped_no_git"]:
        lines.append(f"skipped (git not installed): {len(r['skipped_no_git'])} history case(s)")
    return "\n".join(lines)


def write_report(report: dict, prefix: str) -> None:
    data = {k: v for k, v in report.items() if k != "text"}
    Path(prefix + ".json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    Path(prefix + ".txt").write_text(report["text"] + "\n", encoding="utf-8")


__all__ = ["DEFAULT_SEED", "Case", "build_cases", "run_bench", "write_report"]
