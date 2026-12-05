#!/usr/bin/env bash
# macOS build: dist/NightExpress.app and dist/NightExpress-<version>.dmg.
# Needs: pip install -e ".[dev]" (PyInstaller, dmgbuild), Monaco and xterm.js fetched.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-.venv/bin/python}"
BUILD=build/macos

echo "==> monaco";   "$PY" scripts/fetch_monaco.py
echo "==> xterm.js"; "$PY" scripts/fetch_xterm.py

echo "==> icon"
ICONSET="$BUILD/NightExpress.iconset"
rm -rf "$ICONSET" && mkdir -p "$ICONSET"
QT_QPA_PLATFORM=offscreen "$PY" - "$ICONSET" <<'EOF'
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

app = QGuiApplication([])
renderer = QSvgRenderer("src/nightexpress/resources/icons/app/nightexpress.svg")
out = Path(sys.argv[1])
for size in (16, 32, 128, 256, 512):
    for scale in (1, 2):
        px = size * scale
        image = QImage(px, px, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter, QRectF(0, 0, px, px))
        painter.end()
        suffix = "@2x" if scale == 2 else ""
        image.save(str(out / f"icon_{size}x{size}{suffix}.png"))
EOF
iconutil -c icns "$ICONSET" -o "$BUILD/NightExpress.icns"

echo "==> pyinstaller"
"$PY" -m PyInstaller --noconfirm --clean --log-level WARN \
  --distpath dist --workpath "$BUILD/work" packaging/macos/NightExpress.spec

echo "==> dmg"
VERSION="$("$PY" -c 'import sys; sys.path.insert(0, "src"); import nightexpress; print(nightexpress.__version__)')"
DMG="dist/NightExpress-$VERSION.dmg"
rm -f "$DMG"
# DMG_LANG=uk: the background with the Ukrainian caption (packaging/macos/artwork).
"$PY" -m dmgbuild -s packaging/macos/dmg_settings.py \
  -D app=dist/NightExpress.app -D lang="${DMG_LANG:-en}" NightExpress "$DMG"

echo "OK: dist/NightExpress.app, $DMG"
