"""QR rendering (SVG, PNG and terminal) on top of the vendored Nayuki encoder.

The PNG writer uses only the standard library (zlib, struct): no Pillow needed.
"""

from __future__ import annotations

import hashlib
import struct
import zlib

from ._vendor.qrcodegen import QrCode

_ECC = {"L": QrCode.Ecc.LOW, "M": QrCode.Ecc.MEDIUM, "Q": QrCode.Ecc.QUARTILE, "H": QrCode.Ecc.HIGH}


def qr_matrix(text: str, ecc: str = "M") -> list[list[bool]]:
    """Return the QR module matrix (row-major, True = dark)."""
    qr = QrCode.encode_text(text, _ECC[ecc])
    n = qr.get_size()
    return [[qr.get_module(x, y) for x in range(n)] for y in range(n)]


def qr_svg(text: str, ecc: str = "M", border: int = 4, module_px: int = 8) -> str:
    """A self-contained SVG; one <path> with a square per dark module."""
    m = qr_matrix(text, ecc)
    n = len(m)
    dim = n + 2 * border
    cells = " ".join(
        f"M{x + border},{y + border}h1v1h-1z" for y in range(n) for x in range(n) if m[y][x]
    )
    px = dim * module_px
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" viewBox="0 0 {dim} {dim}" '
        f'width="{px}" height="{px}" shape-rendering="crispEdges">\n'
        f'<rect width="100%" height="100%" fill="#FFFFFF"/>\n'
        f'<path d="{cells}" fill="#000000"/>\n'
        "</svg>\n"
    )


def qr_png(text: str, ecc: str = "M", border: int = 4, module_px: int = 8) -> bytes:
    """An 8-bit grayscale PNG: black modules on white, `module_px` pixels per module."""
    m = qr_matrix(text, ecc)
    n = len(m)
    dim = (n + 2 * border) * module_px
    white_row = b"\x00" + b"\xff" * dim  # filter byte 0 (None) + pixels
    rows = []
    for y in range(-border, n + border):
        if not 0 <= y < n:
            rows.append(white_row * module_px)
            continue
        line = bytearray(b"\xff" * (border * module_px))
        for x in range(n):
            line += (b"\x00" if m[y][x] else b"\xff") * module_px
        line += b"\xff" * (border * module_px)
        rows.append((b"\x00" + bytes(line)) * module_px)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", dim, dim, 8, 0, 0, 0, 0)  # 8-bit, grayscale, deflate, no interlace
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")


def qr_filename(uri: str, ext: str) -> str:
    """zcash-payment-<first 8 hex of SHA-256(uri)>.<ext>; the web page names its downloads the same way."""
    return f"zcash-payment-{hashlib.sha256(uri.encode('utf-8')).hexdigest()[:8]}.{ext}"


def qr_terminal(text: str, ecc: str = "M", border: int = 2) -> str:
    """Render with Unicode half blocks (two module rows per text line)."""
    m = qr_matrix(text, ecc)
    n = len(m)

    def dark(x: int, y: int) -> bool:
        return 0 <= x < n and 0 <= y < n and m[y][x]

    lines = []
    for y in range(-border, n + border, 2):
        row = []
        for x in range(-border, n + border):
            top, bot = dark(x, y), dark(x, y + 1)
            # light background, dark modules drawn as spaces on inverted terminals is fragile;
            # draw light modules as blocks so it scans on dark-background terminals.
            row.append({(False, False): "\u2588", (True, False): "\u2584", (False, True): "\u2580", (True, True): " "}[(top, bot)])
        lines.append("".join(row))
    return "\n".join(lines)
