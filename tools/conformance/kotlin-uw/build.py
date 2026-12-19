"""Build a conformance adapter around Unstoppable Wallet's ZIP 321 parser.

    python tools/conformance/kotlin-uw/build.py --wallet <unstoppable-wallet-android checkout> --out <dir>
    python -m zip321 conformance -- java -cp "<dir>/uw-adapter.jar;<dir>/libs/*" zip321kit.uwadapter.AdapterKt

The wallet's AddressUriParser.kt and ZcashRequestUri.kt are compiled unmodified
from the checkout, together with the stubs in this folder (app plumbing the
parser imports) and Adapter.kt. Needs a JDK and, from the Gradle cache of a
previous wallet build, kotlin-compiler-embeddable and its runtime jars, plus
android.jar from the Android SDK (only for android.net.Uri, which the parse path
never calls). Nothing is downloaded. Not run in CI.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARSER_FILES = (
    "walletkit/src/main/java/io/horizontalsystems/walletkit/core/utils/AddressUriParser.kt",
    "walletkit/src/main/java/io/horizontalsystems/walletkit/core/utils/ZcashRequestUri.kt",
)
COMPILER = "kotlin-compiler-embeddable"
COMPILER_DEPS = ("kotlin-stdlib", "kotlin-script-runtime", "kotlin-reflect", "kotlin-daemon-embeddable")


def _jar(cache: Path, group: str, name: str, version: str | None = None) -> Path:
    base = cache / group / name
    versions = sorted((p.name for p in base.iterdir()), key=lambda v: [int(x) if x.isdigit() else x for x in v.replace("-", ".").split(".")]) if base.is_dir() else []
    if version and version in versions:
        versions = [version]
    for v in reversed(versions):
        for jar in (base / v).glob(f"*/{name}-{v}.jar"):
            return jar
    raise SystemExit(f"{group}:{name} not found in {cache}; build the wallet once with Gradle first")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wallet", required=True, help="unstoppable-wallet-android checkout (read only)")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--gradle-cache", default=str(Path.home() / ".gradle/caches/modules-2/files-2.1"))
    ap.add_argument("--android-jar", default=None, help="android.jar (default: newest platform in the Android SDK)")
    args = ap.parse_args()

    wallet, out, cache = Path(args.wallet), Path(args.out), Path(args.gradle_cache)
    sources = [wallet / f for f in PARSER_FILES]
    for s in sources:
        if not s.is_file():
            raise SystemExit(f"missing {s}")
    android_jar = Path(args.android_jar) if args.android_jar else None
    if android_jar is None:
        sdk = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or Path.home() / "AppData/Local/Android/Sdk")
        jars = sorted(sdk.glob("platforms/*/android.jar"))
        if not jars:
            raise SystemExit("android.jar not found; pass --android-jar")
        android_jar = jars[-1]

    compiler = _jar(cache, "org.jetbrains.kotlin", COMPILER)
    kver = compiler.name[len(COMPILER) + 1 : -4]
    deps = [_jar(cache, "org.jetbrains.kotlin", n, kver) for n in COMPILER_DEPS]
    deps.append(_jar(cache, "org.jetbrains.kotlinx", "kotlinx-coroutines-core-jvm"))
    deps.append(_jar(cache, "org.jetbrains", "annotations", "13.0"))
    stdlib = deps[0]

    out.mkdir(parents=True, exist_ok=True)
    libs = out / "libs"
    libs.mkdir(exist_ok=True)
    shutil.copy2(stdlib, libs / stdlib.name)
    shutil.copy2(android_jar, libs / "android.jar")

    sep = os.pathsep
    cmd = [
        "java", "-cp", sep.join(str(p) for p in [compiler, *deps]),
        "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
        "-no-stdlib", "-no-reflect", "-jvm-target", "17",
        "-cp", sep.join([str(stdlib), str(android_jar)]),
        "-d", str(out / "uw-adapter.jar"),
        *[str(s) for s in sources],
        *[str(p) for p in sorted(HERE.glob("*.kt"))],
    ]
    print("compiling with", compiler.name, file=sys.stderr)
    subprocess.run(cmd, check=True)
    for s in sources:
        digest = hashlib.sha256(s.read_bytes()).hexdigest()[:16]
        print(f"{s.relative_to(wallet).as_posix()}  sha256 {digest}", file=sys.stderr)
    jar_cp = sep.join([str(out / "uw-adapter.jar"), str(libs / "*")])
    print(f'java -cp "{jar_cp}" zip321kit.uwadapter.AdapterKt')
    return 0


if __name__ == "__main__":
    sys.exit(main())
