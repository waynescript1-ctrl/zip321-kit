import hashlib
import struct
import zlib

import pytest

from zip321.cli import main
from zip321.qr import qr_filename, qr_matrix, qr_png

ZTS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"
URI = f"zcash:{ZTS}?amount=0.1&memo=T3JkZXIgIzQy"


def read_png(data: bytes):
    """Minimal PNG reader for what qr_png writes: returns (width, height, rows of pixel bytes)."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, chunks = 8, []
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        tag, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
        assert crc == zlib.crc32(tag + body) & 0xFFFFFFFF, tag
        chunks.append((tag, body))
        pos += 12 + length
    assert [t for t, _ in chunks] == [b"IHDR", b"IDAT", b"IEND"]
    w, h, depth, color, comp, flt, interlace = struct.unpack(">IIBBBBB", chunks[0][1])
    assert (depth, color, comp, flt, interlace) == (8, 0, 0, 0, 0)
    raw = zlib.decompress(chunks[1][1])
    assert len(raw) == h * (w + 1)
    rows = [raw[y * (w + 1):(y + 1) * (w + 1)] for y in range(h)]
    assert all(r[0] == 0 for r in rows)
    return w, h, [r[1:] for r in rows]


def test_png_pixels_match_the_matrix():
    m = qr_matrix(URI)
    n, border, scale = len(m), 4, 8
    w, h, rows = read_png(qr_png(URI, border=border, module_px=scale))
    assert w == h == (n + 2 * border) * scale
    for y in range(-border, n + border):
        for x in range(-border, n + border):
            dark = 0 <= x < n and 0 <= y < n and m[y][x]
            # sample the centre of every module
            assert rows[(y + border) * scale + scale // 2][(x + border) * scale + scale // 2] == (0 if dark else 255)
    assert set(b for r in rows for b in r) == {0, 255}


def test_png_is_deterministic_and_small():
    a, b = qr_png(URI), qr_png(URI)
    assert a == b and len(a) < 8000


def test_png_decodes_back_with_opencv():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    img = cv2.imdecode(np.frombuffer(qr_png(URI), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    assert text == URI


def test_png_opens_with_pillow():
    Image = pytest.importorskip("PIL.Image")
    import io

    im = Image.open(io.BytesIO(qr_png(URI)))
    n = len(qr_matrix(URI))
    assert im.size == ((n + 8) * 8,) * 2 and im.mode == "L"


def test_filename_uses_a_short_uri_hash():
    assert qr_filename(URI, "png") == "zcash-payment-" + hashlib.sha256(URI.encode()).hexdigest()[:8] + ".png"
    assert qr_filename(URI + "1", "png") != qr_filename(URI, "png")


def test_cli_qr_png(tmp_path, capsys):
    out = tmp_path / "out.png"
    assert main(["qr", URI, "--png", str(out)]) == 0
    assert out.read_bytes() == qr_png(URI)
    assert "QR saved to" in capsys.readouterr().err


def test_cli_qr_default_name_and_svg(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["qr", URI, "--png", "--svg"]) == 0
    assert (tmp_path / qr_filename(URI, "png")).read_bytes()[:4] == b"\x89PNG"
    assert (tmp_path / qr_filename(URI, "svg")).read_text().startswith("<?xml")


def test_cli_qr_terminal_by_default(capsys):
    assert main(["qr", URI]) == 0
    assert "\u2588" in capsys.readouterr().out


def test_cli_qr_refuses_an_invalid_uri(tmp_path, capsys):
    out = tmp_path / "bad.png"
    assert main(["qr", f"zcash:{ZTS}?memo=SGk=", "--png", str(out)]) == 1
    assert "INVALID_MEMO" in capsys.readouterr().err
    assert not out.exists()


def test_cli_make_png(tmp_path, capsys):
    out = tmp_path / "m.png"
    assert main(["make", "--to", ZTS, "--amount", "0.1", "--png", str(out)]) == 0
    uri = capsys.readouterr().out.splitlines()[0]
    assert out.read_bytes() == qr_png(uri)
