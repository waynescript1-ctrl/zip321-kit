"""Conformance adapter for the zip321 Python library.

    python -m zip321 conformance -- python adapters/python_adapter.py

Reads one URI on stdin and prints one JSON line (see zip321/conformance.py).
Copy this file as a template for an adapter around another parser.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zip321.cli import _cmd_adapter  # noqa: E402

if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(_cmd_adapter(None))
