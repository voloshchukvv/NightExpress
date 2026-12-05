"""Render the app SVG into a multi-size Windows .ico (PNG-compressed entries, Windows Vista+).

Usage (scripts/build_windows_app.ps1 runs it):
    python packaging/windows/make_icon.py build/windows/NightExpress.ico
"""

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[2]
SVG = ROOT / "src" / "nightexpress" / "resources" / "icons" / "app" / "nightexpress.svg"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def png(renderer: QSvgRenderer, px: int) -> bytes:
    image = QImage(px, px, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, px, px))
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data.data())


def main() -> None:
    out = Path(sys.argv[1])
    app = QGuiApplication([])  # noqa: F841 - QPainter needs it
    renderer = QSvgRenderer(str(SVG))
    images = [png(renderer, px) for px in SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))  # reserved, type 1 = icon, count
    offset = len(header) + 16 * len(images)
    entries = b""
    for px, data in zip(SIZES, images, strict=True):
        side = 0 if px == 256 else px  # 0 means 256
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(header + entries + b"".join(images))
    print(f"{out}: {', '.join(map(str, SIZES))}")


if __name__ == "__main__":
    main()
