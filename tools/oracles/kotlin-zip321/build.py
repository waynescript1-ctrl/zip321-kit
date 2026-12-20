"""Build the fuzz oracle around org.zecdev:zip321 1.0.2 (Zodl Android's ZIP 321 parser).

    python tools/oracles/kotlin-zip321/build.py

Writes build/zecdev-oracle.jar and build/libs/*.jar in this folder (git-ignored).
Fetches the library and its runtime jars from Maven Central with the checks of
tools/conformance/kotlin-zecdev/build.py (sha1 for each, pinned sha256 for the
library) and compiles Batch.kt with kotlin-compiler-embeddable from the Gradle
cache. Needs a JDK 21+. `python -m zip321 fuzz` picks the jar up when present.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONF = HERE.parents[1] / "conformance" / "kotlin-zecdev" / "build.py"


def _conformance_build():
    spec = importlib.util.spec_from_file_location("zecdev_build", CONF)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(CONF.parents[1] / "kotlin-uw"))
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(HERE / "build"))
    ap.add_argument("--gradle-cache", default=str(Path.home() / ".gradle/caches/modules-2/files-2.1"))
    args = ap.parse_args()
    b = _conformance_build()

    out, cache = Path(args.out), Path(args.gradle_cache)
    libs = out / "libs"
    libs.mkdir(parents=True, exist_ok=True)
    jars = [b.fetch(*coord, libs) for coord in b.RUNTIME]
    digest = hashlib.sha256(jars[0].read_bytes()).hexdigest()
    if digest != b.LIBRARY_SHA256:
        raise SystemExit(f"{jars[0].name}: sha256 {digest}, expected {b.LIBRARY_SHA256}")

    compiler = b._jar(cache, "org.jetbrains.kotlin", b.COMPILER)
    kver = compiler.name[len(b.COMPILER) + 1 : -4]
    deps = [b._jar(cache, "org.jetbrains.kotlin", n, kver) for n in b.COMPILER_DEPS]
    deps.append(b._jar(cache, "org.jetbrains.kotlinx", "kotlinx-coroutines-core-jvm"))
    deps.append(b._jar(cache, "org.jetbrains", "annotations", "13.0"))
    sep = os.pathsep
    subprocess.run([
        os.environ.get("JAVA", "java"), "-cp", sep.join(str(p) for p in [compiler, *deps]),
        "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
        "-no-stdlib", "-no-reflect", "-jvm-target", "21",
        "-cp", sep.join(str(j) for j in jars),
        "-d", str(out / "zecdev-oracle.jar"), str(HERE / "Batch.kt"),
    ], check=True)
    print(f"{jars[0].name}  sha256 {digest}", file=sys.stderr)
    print(out / "zecdev-oracle.jar")
    return 0


if __name__ == "__main__":
    sys.exit(main())
