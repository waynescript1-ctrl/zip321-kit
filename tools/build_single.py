"""Build dist/zip321-kit.html: the web page as one file, every script and style inlined.

    python tools/build_single.py          # write dist/zip321-kit.html
    python tools/build_single.py --check  # exit 1 if it is out of date

The Content-Security-Policy stays as strict as the multi-file page: instead of
allowing inline code in general, it lists the SHA-256 hash of each inlined
script and of the stylesheet, so only this exact code can run. Still no
network access (connect-src 'none').
"""

from __future__ import annotations

import base64
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
OUT = ROOT / "dist" / "zip321-kit.html"


def _hash(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode() + "'"


def _read(name: str) -> str:
    text = (WEB / name).read_text(encoding="utf-8").replace("\r\n", "\n")
    if re.search(r"</(script|style)", text, re.I):
        raise SystemExit(f"{name} contains a closing script/style tag and cannot be inlined")
    return text


def render() -> str:
    html = (WEB / "index.html").read_text(encoding="utf-8").replace("\r\n", "\n")
    hashes: list[str] = []

    def script(m: re.Match) -> str:
        code = "\n" + _read(m.group(1))
        hashes.append(_hash(code))
        return f"<script>{code}</script>"

    def style(m: re.Match) -> str:
        css = "\n" + _read(m.group(1))
        style.hash = _hash(css)
        return f"<style>{css}</style>"

    html, n_css = re.subn(r'<link rel="stylesheet" href="([\w.-]+)">', style, html)
    html, n_js = re.subn(r'<script src="([\w.-]+)"></script>', script, html)
    if n_css != 1 or n_js < 1:
        raise SystemExit("unexpected index.html structure")
    csp_old = "script-src 'self'; style-src 'self';"
    if csp_old not in html:
        raise SystemExit("CSP in index.html changed; update tools/build_single.py")
    html = html.replace(csp_old, f"script-src {' '.join(hashes)}; style-src {style.hash};")
    html = html.replace("img-src 'self' data: blob:", "img-src data: blob:")
    head = "<!-- Built by tools/build_single.py from web/. One file, works offline: save it and open it in a browser. -->\n"
    return html.replace("<!DOCTYPE html>\n", "<!DOCTYPE html>\n" + head, 1)


def main() -> int:
    text = render()
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("dist/zip321-kit.html is out of date; run python tools/build_single.py", file=sys.stderr)
            return 1
        return 0
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(text.encode()) // 1024} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
