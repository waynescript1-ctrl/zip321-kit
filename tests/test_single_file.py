"""dist/zip321-kit.html: the whole page in one file (tools/build_single.py)."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "dist" / "zip321-kit.html"


def test_single_file_is_up_to_date():
    r = subprocess.run([sys.executable, "tools/build_single.py", "--check"], cwd=ROOT)
    assert r.returncode == 0, "run python tools/build_single.py"


def test_single_file_loads_nothing_else():
    html = HTML.read_text(encoding="utf-8")
    assert not re.search(r"<script[^>]+src=", html)
    assert "<link" not in html
    assert "connect-src 'none'" in html and "'unsafe-inline'" not in html and "'self'" not in html


def test_single_file_csp_hashes_match_inline_code():
    import base64
    import hashlib

    html = HTML.read_text(encoding="utf-8")
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"', html).group(1)
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert len(scripts) == 5
    for code in scripts:
        h = base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()
        assert f"'sha256-{h}'" in csp
    for name in ("Zip321Invoice", "Zip321I18N", "qrcodegen"):
        assert name in html
