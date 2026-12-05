# PyInstaller spec for NightExpress.app; run through scripts/build_macos_app.sh.
# SPECPATH is the folder of this file; the paths below are relative to the repository.
from pathlib import Path

from packaging.version import Version
from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parents[1]
BUILD = ROOT / "build" / "macos"
VERSION = (ROOT / "src" / "nightexpress" / "__init__.py").read_text().split('__version__ = "')[1]
VERSION = VERSION.split('"')[0]  # 0.1.0b0
# The numbers alone, whatever the rest is (b0, rc1, .dev1, .post2): 0.1.0.
RELEASE = (*Version(VERSION).release, 0, 0, 0)
SHORT_VERSION = ".".join(map(str, RELEASE[:3]))

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=collect_data_files("nightexpress", include_py_files=False),
    hiddenimports=["nightexpress"],
    # Not used; QtWebEngine would otherwise drag in every QML module (~100 MB).
    excludes=["tkinter", "pytest", "pytestqt", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtQuickWidgets", "PySide6.QtQuick3D", "PySide6.QtOpenGL"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NightExpress",
    console=False,
    argv_emulation=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="NightExpress")
app = BUNDLE(
    coll,
    name="NightExpress.app",
    icon=str(BUILD / "NightExpress.icns"),
    bundle_identifier="io.github.voloshchukvv.nightexpress",
    version=SHORT_VERSION,
    info_plist={
        "CFBundleDisplayName": "NightExpress",
        "CFBundleShortVersionString": SHORT_VERSION,
        "CFBundleVersion": VERSION,
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
        "LSApplicationCategoryType": "public.app-category.developer-tools",
    },
)
