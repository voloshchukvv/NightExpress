"""The operating system NightExpress runs on.

The one place that tells macOS, Windows and Linux apart for what the user sees: shortcuts,
the help articles (``<!-- only: windows -->`` blocks), paths, the name of the file manager.
Code that needs the difference asks ``IS_MAC`` / ``IS_WINDOWS`` here instead of ``sys.platform``;
code that must be testable for every system takes the name (``MAC``, ``WINDOWS``, ``LINUX``) as
an argument, with ``CURRENT`` as the default.
"""

from __future__ import annotations

import sys

MAC, WINDOWS, LINUX = "mac", "windows", "linux"
ALL = (MAC, WINDOWS, LINUX)


def system_of(platform: str) -> str:
    """``sys.platform`` -> ``MAC``, ``WINDOWS`` or ``LINUX`` (every other Unix counts as Linux)."""
    if platform == "darwin":
        return MAC
    if platform.startswith("win"):
        return WINDOWS
    return LINUX


CURRENT = system_of(sys.platform)
IS_MAC = CURRENT == MAC
IS_WINDOWS = CURRENT == WINDOWS

# Device names Windows keeps for itself in every folder, with any extension: "con", "nul.rs".
WINDOWS_DEVICE_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{n}" for n in range(1, 10)}
    | {f"lpt{n}" for n in range(1, 10)}
)


def windows_device_name(name: str) -> bool:
    """True for a name Windows refuses as a device: ``CON``, ``nul.rs``, ``aux .txt``.

    Checked on every system, so that a project made on a Mac still opens on Windows.
    """
    return name.split(".", 1)[0].rstrip(" ").casefold() in WINDOWS_DEVICE_NAMES
