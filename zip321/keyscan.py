"""Find Zcash secrets in a working tree and, with ``--history``, in every blob of its git history.

``python -m zip321 keyscan [PATH] [--history]`` is a pre-commit / CI gate: exit 1 on any finding,
0 when clean, 2 when PATH does not exist (or ``--history`` is asked outside a git repository).

What counts (the detectors of ``scan`` and ``guard``, kept strict so random strings do not count):

* a BIP 39 seed phrase: 12 or more English words in a row (``--seed-words``) holding a 12/15/18/21/24-word
  window whose BIP 39 checksum is valid (ordinary prose made of list words does not count);
* Sapling spending keys and Unified/Sapling viewing keys, only when the Bech32/Bech32m checksum is valid;
* a BIP 32 extended private key (``xprv``/``tprv``), a WIF private key and a Sprout spending key,
  only when the Base58Check checksum is valid;
* any of the above wrapped in one base64 or hex blob (decoded one level, as the guard does for memos);
* wallet files by name (``wallet.dat``, ``zecwallet-light-wallet.dat``, ``zingo-wallet.dat`` ...).

A key is never printed: each line gives the file, the line, the commit (history hits), the kind and a
fingerprint ``first 6 characters:sha256[:12]``. Known test fixtures are allowed by listing their
fingerprint (or only its sha256 part) in ``.zip321-keyscan-allow`` at PATH, one per line, ``#`` comments.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .encoding import EncodingError, base58check_decode, bech32_decode
from .guard import _unwrapped
from .scan import _B58_RE, _KEY_HRPS, _KEY_RE, _WORD_RE, _XPRV_RE, MAX_FILE, SEED_WORDS, _files, _line_of, _seed_runs

ALLOW_FILE = ".zip321-keyscan-allow"
WALLET_NAMES = {"wallet.dat", "zecwallet-light-wallet.dat", "zingo-wallet.dat", "zcash-wallet.dat",
                "zecwallet-wallet.dat", "ywallet.db", "zashi-wallet.db"}
_BLOB_RE = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{24,}={0,2}(?![A-Za-z0-9+/_=-])")


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    kind: str
    fingerprint: str
    commit: str = ""

    def format(self) -> str:
        where = f"{self.commit} " if self.commit else ""
        return f"{where}{self.path}:{self.line}: {self.kind}: {self.fingerprint}"


def fingerprint(secret: str | bytes) -> str:
    raw = secret if isinstance(secret, bytes) else secret.encode("utf-8")
    head = "<bin>" if isinstance(secret, bytes) else secret[:6]
    return f"{head}:{hashlib.sha256(raw).hexdigest()[:12]}"


@lru_cache(maxsize=1)
def _index() -> dict[str, int]:
    return {w: i for i, w in enumerate(_vendor_words())}


def _vendor_words() -> list[str]:
    from importlib import resources

    return resources.files("zip321").joinpath("_vendor/bip39_english.txt").read_text(encoding="ascii").split()


def _valid_mnemonic(words: list[str], seed_words: int) -> str | None:
    """The first 12/15/18/21/24-word window of ``words`` whose BIP 39 checksum is valid, as one string."""
    idx = _index()
    for i in range(len(words)):
        for n in (12, 15, 18, 21, 24):
            if n < seed_words or i + n > len(words):
                continue
            w = words[i:i + n]
            if any(x not in idx for x in w):
                continue
            bits = "".join(f"{idx[x]:011b}" for x in w)
            cs = n // 3
            entropy = int(bits[:-cs], 2).to_bytes((len(bits) - cs) // 8, "big")
            if f"{hashlib.sha256(entropy).digest()[0]:08b}"[:cs] == bits[-cs:]:
                return " ".join(w)
    return None


def _secrets(text: str, seed_words: int, depth: int = 0):
    """(offset, kind, secret) for every validated secret in ``text``."""
    for start, count in _seed_runs(text, seed_words):
        words = [m.group().lower() for m, _ in zip(_WORD_RE.finditer(text, start), range(count))]
        phrase = _valid_mnemonic(words, seed_words)
        if phrase:
            yield start, "seed phrase", phrase
    for m in _KEY_RE.finditer(text):
        try:
            bech32_decode(m.group())
        except EncodingError:
            continue
        yield m.start(), _KEY_HRPS[int(m.lastgroup[1:])][1], m.group()
    for m in _XPRV_RE.finditer(text):
        try:
            base58check_decode(m.group())
        except EncodingError:
            continue
        yield m.start(), "BIP 32 extended private key", m.group()
    for m in _B58_RE.finditer(text):
        try:
            body = base58check_decode(m.group())
        except EncodingError:
            continue
        if body[:1] in (b"\x80", b"\xef") and len(body) in (33, 34):
            yield m.start(), "transparent private key (WIF)", m.group()
        elif body[:2] in (b"\xab\x36", b"\xac\x08") and len(body) == 34:
            yield m.start(), "Sprout spending key", m.group()
    if depth == 0:
        for m in _BLOB_RE.finditer(text):
            for decoded in _unwrapped(m.group())[1:]:
                for _, kind, secret in _secrets(decoded, seed_words, 1):
                    yield m.start(), f"{kind} (base64/hex-wrapped)", secret


def scan_blob(raw: bytes, path: str, seed_words: int = SEED_WORDS, commit: str = "") -> list[Hit]:
    if Path(path).name.lower() in WALLET_NAMES:
        return [Hit(path, 0, "wallet file", fingerprint(raw), commit)]
    if len(raw) > MAX_FILE or b"\x00" in raw[:8192]:
        return []
    text = raw.decode("utf-8", errors="replace")
    seen, out = set(), []
    for pos, kind, secret in _secrets(text, seed_words):
        h = Hit(path, _line_of(text, pos), kind, fingerprint(secret), commit)
        if (h.line, h.fingerprint) not in seen:
            seen.add((h.line, h.fingerprint))
            out.append(h)
    return sorted(out, key=lambda h: (h.line, h.kind))


def _git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True, check=True).stdout


def _history(root: Path, seed_words: int) -> list[Hit]:
    paths: dict[str, str] = {}
    for line in _git(root, "rev-list", "--all", "--objects").decode("utf-8", "replace").splitlines():
        sha, _, name = line.partition(" ")
        if name and sha not in paths:
            paths[sha] = name
    if not paths:
        return []
    out = _git(root, "cat-file", "--batch", data="".join(f"{s}\n" for s in paths).encode())
    hits, pos = [], 0
    while pos < len(out):
        nl = out.index(b"\n", pos)
        sha, typ, size = out[pos:nl].decode().split()
        size = int(size)
        body = out[nl + 1: nl + 1 + size]
        pos = nl + 1 + size + 1
        if typ != "blob":
            continue
        found = scan_blob(body, paths[sha], seed_words)
        if found:
            log = _git(root, "log", "--all", "--reverse", "--format=%h", f"--find-object={sha}").decode().split()
            commit = log[0] if log else sha[:7]
            hits += [Hit(h.path, h.line, h.kind, h.fingerprint, commit) for h in found]
    return hits


def load_allow(root: Path) -> set[str]:
    f = root / ALLOW_FILE
    if not f.is_file():
        return set()
    allow = set()
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            allow.add(line)
            allow.add(line.rsplit(":", 1)[-1])
    return allow


def keyscan(path: str = ".", history: bool = False, seed_words: int = SEED_WORDS) -> tuple[list[Hit], int]:
    """(findings not allowlisted, how many were allowlisted)."""
    root = Path(path)
    if not root.exists():
        raise FileNotFoundError(path)
    base = root if root.is_dir() else root.parent
    hits: list[Hit] = []
    ignored: set[str] = set()
    if root.is_dir():  # skip what git ignores (caches, build output) when PATH is in a repository
        try:
            out = _git(root, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z")
            ignored = {p.rstrip("/") for p in out.decode("utf-8", "replace").split("\0") if p}
        except (OSError, subprocess.CalledProcessError):
            ignored = set()
    for f in _files(root):
        if ignored:
            r = f.relative_to(root).as_posix()
            if any(r == i or r.startswith(i + "/") for i in ignored):
                continue
        try:
            raw = f.read_bytes()
        except OSError:
            continue
        rel = f.relative_to(base).as_posix() if root.is_dir() else f.name
        hits += scan_blob(raw, rel, seed_words)
    if history:
        top = _git(base, "rev-parse", "--show-toplevel").decode().strip()
        seen = {(h.path, h.fingerprint) for h in hits}
        for h in _history(Path(top), seed_words):
            if (h.path, h.fingerprint) not in seen:  # already reported from the working tree, or an older blob
                seen.add((h.path, h.fingerprint))
                hits.append(h)
    allow = load_allow(base)
    kept = [h for h in hits if h.fingerprint not in allow and h.fingerprint.rsplit(":", 1)[-1] not in allow]
    return kept, len(hits) - len(kept)


def _gh_escape(s: str, prop: bool = False) -> str:
    s = s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return s.replace(":", "%3A").replace(",", "%2C") if prop else s


def format_github(hits: list[Hit], prefix: str = "") -> list[str]:
    """GitHub Actions workflow commands: one ``::error file=...,line=...::kind fingerprint`` per finding.

    ``prefix`` is prepended to each path so it is relative to the repository root (when PATH is a subdirectory).
    A history hit names the commit in the message; a wallet file (line 0) is annotated on line 1.
    """
    out = []
    for h in hits:
        path = f"{prefix.rstrip('/')}/{h.path}" if prefix and prefix not in (".", "./") else h.path
        msg = f"{h.kind} {h.fingerprint}" + (f" (in commit {h.commit}, still in history)" if h.commit else "")
        out.append(f"::error file={_gh_escape(path, True)},line={max(h.line, 1)},"
                   f"title={_gh_escape('zip321 keyscan', True)}::{_gh_escape(msg)}")
    return out


def to_sarif(hits: list[Hit], prefix: str = "") -> dict:
    """SARIF 2.1.0 (GitHub code scanning, GitLab, VS Code SARIF viewer). One rule per kind; the key is never included."""
    from . import __version__

    kinds = sorted({h.kind for h in hits})
    rule_id = {k: "zcash-" + re.sub(r"[^a-z0-9]+", "-", k.lower()).strip("-") for k in kinds}
    results = []
    for h in hits:
        path = f"{prefix.rstrip('/')}/{h.path}" if prefix and prefix not in (".", "./") else h.path
        text = f"{h.kind} {h.fingerprint}" + (f" (in commit {h.commit}, still in history)" if h.commit else "")
        results.append({
            "ruleId": rule_id[h.kind],
            "level": "error",
            "message": {"text": text},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": path},
                                                "region": {"startLine": max(h.line, 1)}}}],
            "partialFingerprints": {"zip321KeyFingerprint/v1": h.fingerprint.rsplit(":", 1)[-1]},
            **({"properties": {"commit": h.commit}} if h.commit else {}),
        })
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "zip321 keyscan", "version": __version__,
                "informationUri": "https://github.com/waynescript1-ctrl/zip321-kit",
                "rules": [{"id": rule_id[k], "name": rule_id[k], "shortDescription": {"text": f"Zcash secret: {k}"},
                           "defaultConfiguration": {"level": "error"}} for k in kinds],
            }},
            "results": results,
        }],
    }


__all__ = ["ALLOW_FILE", "Hit", "fingerprint", "format_github", "keyscan", "load_allow", "scan_blob", "to_sarif"]
