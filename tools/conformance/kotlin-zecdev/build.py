"""Build a conformance adapter around org.zecdev:zip321 1.0.2 (Zodl Android's ZIP 321 parser).

    python tools/conformance/kotlin-zecdev/build.py --out <dir>
    python -m zip321 conformance -- java -cp "<dir>/zecdev-adapter.jar;<dir>/libs/*" zip321kit.zecdevadapter.AdapterKt

Downloads the library and its runtime dependencies from Maven Central (versions
from the library's POM; each file checked against Maven Central's .sha1 and the
library jar also against the SHA-256 pinned below), then compiles Adapter.kt
with kotlin-compiler-embeddable from the Gradle cache. Needs a JDK 21+ (the
library ships Java 21 bytecode). Not run in CI.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kotlin-uw"))
from build import COMPILER, COMPILER_DEPS, _jar  # noqa: E402

CENTRAL = "https://repo1.maven.org/maven2"
LIBRARY = ("org.zecdev", "zip321", "1.0.2")
LIBRARY_SHA256 = "ce2568ce4ae04a685aa2722480868933201585c19ca61a24a16a7f492b3704e1"
RUNTIME = (
    LIBRARY,
    ("org.jetbrains.kotlin", "kotlin-stdlib", "2.0.20"),
    ("org.apache.commons", "commons-math3", "3.6.1"),
    ("io.github.copper-leaf", "kudzu-core-jvm", "5.1.0"),
    ("com.google.guava", "guava", "31.1-jre"),
    ("com.google.guava", "failureaccess", "1.0.1"),
)


def fetch(group: str, name: str, version: str, libs: Path) -> Path:
    rel = f"{group.replace('.', '/')}/{name}/{version}/{name}-{version}.jar"
    dest = libs / f"{name}-{version}.jar"
    if not dest.is_file():
        with urllib.request.urlopen(f"{CENTRAL}/{rel}", timeout=60) as r:
            data = r.read()
        with urllib.request.urlopen(f"{CENTRAL}/{rel}.sha1", timeout=60) as r:
            want = r.read().decode().split()[0].strip()
        if hashlib.sha1(data).hexdigest() != want:
            raise SystemExit(f"sha1 mismatch for {rel}")
        dest.write_bytes(data)
    return dest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--gradle-cache", default=str(Path.home() / ".gradle/caches/modules-2/files-2.1"))
    args = ap.parse_args()

    out, cache = Path(args.out), Path(args.gradle_cache)
    libs = out / "libs"
    libs.mkdir(parents=True, exist_ok=True)
    jars = [fetch(*coord, libs) for coord in RUNTIME]
    digest = hashlib.sha256(jars[0].read_bytes()).hexdigest()
    if digest != LIBRARY_SHA256:
        raise SystemExit(f"{jars[0].name}: sha256 {digest}, expected {LIBRARY_SHA256}")

    compiler = _jar(cache, "org.jetbrains.kotlin", COMPILER)
    kver = compiler.name[len(COMPILER) + 1 : -4]
    deps = [_jar(cache, "org.jetbrains.kotlin", n, kver) for n in COMPILER_DEPS]
    deps.append(_jar(cache, "org.jetbrains.kotlinx", "kotlinx-coroutines-core-jvm"))
    deps.append(_jar(cache, "org.jetbrains", "annotations", "13.0"))

    sep = os.pathsep
    cmd = [
        "java", "-cp", sep.join(str(p) for p in [compiler, *deps]),
        "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
        "-no-stdlib", "-no-reflect", "-jvm-target", "21",
        "-cp", sep.join(str(j) for j in jars),
        "-d", str(out / "zecdev-adapter.jar"),
        str(HERE / "Adapter.kt"),
    ]
    print("compiling with", compiler.name, file=sys.stderr)
    subprocess.run(cmd, check=True)
    print(f"{jars[0].name}  sha256 {digest}", file=sys.stderr)
    jar_cp = sep.join([str(out / "zecdev-adapter.jar"), str(libs / "*")])
    print(f'java -cp "{jar_cp}" zip321kit.zecdevadapter.AdapterKt')
    return 0


if __name__ == "__main__":
    sys.exit(main())
