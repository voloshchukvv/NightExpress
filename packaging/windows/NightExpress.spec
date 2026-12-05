# PyInstaller spec for dist\NightExpress\ (one folder); run through scripts/build_windows_app.ps1.
# SPECPATH is the folder of this file; the paths below are relative to the repository.
from pathlib import Path

from packaging.version import Version
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).parents[1]
BUILD = ROOT / "build" / "windows"
VERSION = (ROOT / "src" / "nightexpress" / "__init__.py").read_text().split('__version__ = "')[1]
VERSION = VERSION.split('"')[0]  # 0.1.0b0
# The numbers alone, whatever the rest is (b0, rc1, .dev1, .post2): 0.1.0.
RELEASE = (*Version(VERSION).release, 0, 0, 0)
SHORT_VERSION = ".".join(map(str, RELEASE[:3]))
NUMBERS = RELEASE[:4]  # (0, 1, 0, 0)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    # pywinpty (the terminal tab): its DLLs and the helper executables next to the extension.
    binaries=collect_dynamic_libs("winpty"),
    datas=collect_data_files("nightexpress", include_py_files=False)
    + collect_data_files("winpty", includes=["*.exe"]),
    hiddenimports=["nightexpress", "winpty"],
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
    icon=str(BUILD / "NightExpress.ico"),
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", "voloshchukvv"),
                StringStruct("FileDescription", "NightExpress"),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", "NightExpress"),
                StringStruct("OriginalFilename", "NightExpress.exe"),
                StringStruct("ProductName", "NightExpress"),
                StringStruct("ProductVersion", VERSION),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    ),
)
coll = COLLECT(exe, a.binaries, a.datas, name="NightExpress")
