import xml.etree.ElementTree as ET

import pytest

from zip321.qr import qr_matrix, qr_svg, qr_terminal

URI = "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?amount=0.1&memo=T3JkZXIgIzQy"


def test_matrix_is_square_with_finder_patterns():
    m = qr_matrix(URI)
    n = len(m)
    assert all(len(r) == n for r in m) and (n - 17) % 4 == 0
    for x0, y0 in ((0, 0), (n - 7, 0), (0, n - 7)):
        assert all(m[y0][x0 + i] and m[y0 + 6][x0 + i] and m[y0 + i][x0] and m[y0 + i][x0 + 6] for i in range(7))


def test_svg_is_wellformed_and_counts_modules():
    svg = qr_svg(URI, border=4)
    root = ET.fromstring(svg.split("\n", 1)[1])
    n = len(qr_matrix(URI))
    assert root.get("viewBox") == f"0 0 {n + 8} {n + 8}"
    path = root.find("{http://www.w3.org/2000/svg}path").get("d")
    assert path.count("M") == sum(map(sum, qr_matrix(URI)))


def test_higher_ecc_is_not_smaller():
    assert len(qr_matrix(URI, "H")) >= len(qr_matrix(URI, "L"))


def test_terminal_render_size():
    n = len(qr_matrix(URI))
    lines = qr_terminal(URI, border=2).splitlines()
    assert len(lines[0]) == n + 4 and len(lines) == (n + 4 + 1) // 2


def test_qr_decodes_back_with_opencv():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    m = qr_matrix(URI)
    n, border, scale = len(m), 4, 8
    img = np.full(((n + 2 * border) * scale,) * 2, 255, dtype=np.uint8)
    for y in range(n):
        for x in range(n):
            if m[y][x]:
                img[(y + border) * scale:(y + border + 1) * scale, (x + border) * scale:(x + border + 1) * scale] = 0
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    assert text == URI
