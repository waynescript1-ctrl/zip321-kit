"""Run the ZIP 321 conformance vectors against any parser.

A parser is plugged in through a command-line *adapter*: a program that reads
one URI on stdin and prints one JSON object on stdout:

    {"ok": true, "payments": [{"index": 0, "address": "...", "amount_zat": "100000000",
                               "memo_hex": "...", "label": null, "message": null}]}
    {"ok": false, "error": "ANY_CODE"}

Only ``ok`` is required. Payment fields that the adapter prints are compared
with the expected values; fields it leaves out are not. Error codes are
reported as an agreement score, not as failures (unless ``strict_codes``),
because every implementation names its errors differently.

Environment passed to the adapter:
  ZIP321_NETWORK            main|test|regtest, for vectors tagged network-context
  ZIP321_SKIP_ADDRESS_CHECK 1, for placeholder-address vectors (only when included)
"""

from __future__ import annotations

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

DEFAULT_SKIP = ("placeholder-address",)
COMPARED = ("index", "address", "amount_zat", "memo_hex", "label", "message", "asset", "other_params")


def load_vectors(path: str | Path | None = None) -> dict:
    if path is None:
        text = resources.files("zip321").joinpath("vectors/zip321-vectors.json").read_text(encoding="utf-8")
    else:
        text = Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def select(vectors: list[dict], skip_tags=DEFAULT_SKIP, only_tags=(), ids=()) -> tuple[list[dict], list[dict]]:
    chosen, skipped = [], []
    for v in vectors:
        tags = set(v.get("tags", ()))
        if ids and v["id"] not in ids:
            continue
        if (only_tags and not tags & set(only_tags)) or tags & set(skip_tags):
            skipped.append(v)
        else:
            chosen.append(v)
    return chosen, skipped


def vector_env(v: dict) -> dict[str, str]:
    env = {}
    if v.get("network"):
        env["ZIP321_NETWORK"] = v["network"]
    if "placeholder-address" in v.get("tags", ()):
        env["ZIP321_SKIP_ADDRESS_CHECK"] = "1"
    return env


@dataclass
class Outcome:
    vector: dict
    passed: bool
    reason: str = ""
    code_match: bool | None = None  # for invalid vectors when the adapter gave a code
    output: dict | None = None


@dataclass
class Report:
    outcomes: list[Outcome] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)

    @property
    def passed(self) -> int:
        return sum(o.passed for o in self.outcomes)

    @property
    def failed(self) -> list[Outcome]:
        return [o for o in self.outcomes if not o.passed]

    @property
    def code_stats(self) -> tuple[int, int]:
        rated = [o for o in self.outcomes if o.code_match is not None]
        return sum(o.code_match for o in rated), len(rated)

    def to_json(self) -> dict:
        agree, rated = self.code_stats
        return {
            "total": len(self.outcomes),
            "passed": self.passed,
            "failed": len(self.failed),
            "skipped": len(self.skipped),
            "error_code_agreement": {"same": agree, "of": rated},
            "failures": [
                {"id": o.vector["id"], "uri": o.vector["uri"], "reason": o.reason, "why": o.vector.get("why")}
                for o in self.failed
            ],
        }


def compare(v: dict, out: dict, strict_codes: bool = False) -> Outcome:
    if not isinstance(out, dict) or not isinstance(out.get("ok"), bool):
        return Outcome(v, False, "adapter output has no boolean 'ok'", output=out if isinstance(out, dict) else None)
    if not v["valid"]:
        if out["ok"]:
            return Outcome(v, False, f"accepted, expected rejection ({v['error']})", output=out)
        code = out.get("error")
        match = None if code is None else code == v["error"]
        if strict_codes and not match:
            return Outcome(v, False, f"rejected with {code}, expected {v['error']}", match, out)
        return Outcome(v, True, "", match, out)
    if not out["ok"]:
        return Outcome(v, False, f"rejected ({out.get('error')}), expected valid", output=out)
    if "payments" not in out:
        return Outcome(v, True, "", output=out)
    got = sorted(out["payments"], key=lambda p: p.get("index", 0))
    want = v["payments"]
    if len(got) != len(want):
        return Outcome(v, False, f"{len(got)} payments, expected {len(want)}", output=out)
    for g, w in zip(got, want):
        for k in COMPARED:
            if k not in g:
                continue
            expected = w.get(k, {} if k == "other_params" else None)
            if g[k] != expected:
                return Outcome(v, False, f"payment {w['index']}: {k} = {g[k]!r}, expected {expected!r}", output=out)
    return Outcome(v, True, "", output=out)


def run_command(cmd: str, v: dict, timeout: float = 30.0) -> dict:
    env = {**os.environ, **vector_env(v)}
    env.setdefault("PYTHONIOENCODING", "utf-8")
    try:
        proc = subprocess.run(
            cmd, shell=True, input=v["uri"].encode("utf-8"), capture_output=True, timeout=timeout, env=env
        )
    except subprocess.TimeoutExpired:
        return {"ok": None, "_crash": "timeout"}
    text = proc.stdout.decode("utf-8", "replace").strip()
    try:
        return json.loads(text.splitlines()[-1] if text else "")
    except (json.JSONDecodeError, IndexError):
        err = proc.stderr.decode("utf-8", "replace").strip()[-300:]
        return {"ok": None, "_crash": f"exit {proc.returncode}, stdout {text[:200]!r}, stderr {err!r}"}


def builtin_adapter(v: dict) -> dict:
    from .cli import adapter_output

    env = vector_env(v)
    return adapter_output(v["uri"], env.get("ZIP321_NETWORK"), env.get("ZIP321_SKIP_ADDRESS_CHECK") == "1")


def run(cmd: str | None, vectors: list[dict], *, jobs: int = 8, strict_codes: bool = False, timeout: float = 30.0) -> Report:
    def one(v: dict) -> Outcome:
        out = builtin_adapter(v) if cmd is None else run_command(cmd, v, timeout)
        if isinstance(out, dict) and out.get("_crash"):
            return Outcome(v, False, "adapter failed: " + out["_crash"])
        return compare(v, out, strict_codes)

    if cmd is None or jobs <= 1:
        outcomes = [one(v) for v in vectors]
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            outcomes = list(pool.map(one, vectors))
    return Report(outcomes)
