"""macOS: the window's content reaches up into the title bar, next to the traffic lights.

Qt draws the client area under a transparent title bar (``ExpandedClientAreaHint``,
``NoTitleBarBackgroundHint``). The rest is done here through the Objective-C runtime: an empty
toolbar in the "unified" style makes the title bar as tall as Finder's or Xcode's, with the
traffic lights centred in it, and the window title macOS would write in the middle is hidden, so
the header row shows only our logo and name. Everything is best effort: without the runtime the
window keeps the plain 28 pt title bar.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import platform
from functools import cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from nightexpress import system

NS_WINDOW_TITLE_HIDDEN = 1  # NSWindowTitleVisibility
NS_WINDOW_TOOLBAR_STYLE_UNIFIED = 3  # a 52 pt title bar, the traffic lights centred in it
NS_WINDOW_ZOOM_BUTTON = 2  # NSWindowButton: the last of the three traffic lights

_P = ctypes.c_void_p


class _CGRect(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_double),
        ("y", ctypes.c_double),
        ("width", ctypes.c_double),
        ("height", ctypes.c_double),
    ]


def uses_title_bar() -> bool:
    """Whether the window puts its header into the title bar: on macOS with the real (Cocoa)
    platform, not in the offscreen tests."""
    return system.IS_MAC and QGuiApplication.platformName() == "cocoa"


def extend_into_title_bar(window: QWidget) -> None:
    """Call before the window is shown."""
    window.setWindowFlag(Qt.WindowType.ExpandedClientAreaHint, True)
    window.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint, True)
    # The layout then starts at the top edge, not under the title bar.
    window.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)


@cache
def _runtime() -> ctypes.CDLL:
    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc") or "libobjc.dylib")
    objc.sel_registerName.restype = _P
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    objc.objc_getClass.restype = _P
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    return objc


def msg_send_name(restype: object, machine: str | None = None) -> str:
    """The objc_msgSend variant for a method returning ``restype`` on ``machine``.

    x86_64 returns a struct bigger than 16 bytes (an NSRect) through a hidden pointer passed
    first, which only objc_msgSend_stret expects; plain objc_msgSend would take that pointer for
    the receiver and crash the app. arm64 has no _stret: any function gets that pointer in x8.
    """
    machine = platform.machine() if machine is None else machine
    big_struct = (
        isinstance(restype, type)
        and issubclass(restype, ctypes.Structure)
        and ctypes.sizeof(restype) > 16
    )
    return "objc_msgSend_stret" if big_struct and machine == "x86_64" else "objc_msgSend"


def _send(restype: object, receiver: int, selector: bytes, *args: tuple[object, object]) -> object:
    """objc_msgSend with typed arguments: ``args`` are (ctypes type, value) pairs."""
    objc = _runtime()
    address = ctypes.cast(getattr(objc, msg_send_name(restype)), _P).value
    function = ctypes.CFUNCTYPE(restype, _P, _P, *(kind for kind, _ in args))(address)
    return function(receiver, objc.sel_registerName(selector), *(value for _, value in args))


def _ns_window(window: QWidget) -> int | None:
    view = int(window.winId())  # the NSView of the window
    return _send(_P, view, b"window") or None  # type: ignore[return-value]


def make_unified_title_bar(window: QWidget) -> bool:
    """A tall title bar with the traffic lights centred in it and no title text; True if it
    worked. Call once the window is shown; the window's safe area then grows to match."""
    try:
        ns_window = _ns_window(window)
        if ns_window is None:
            return False
        objc = _runtime()
        name = _send(
            _P,
            objc.objc_getClass(b"NSString"),
            b"stringWithUTF8String:",
            (ctypes.c_char_p, b"NightExpressTitleBar"),
        )
        toolbar = _send(_P, objc.objc_getClass(b"NSToolbar"), b"alloc")
        toolbar = _send(_P, toolbar, b"initWithIdentifier:", (_P, name))  # type: ignore[arg-type]
        _send(None, ns_window, b"setToolbar:", (_P, toolbar))
        _send(
            None, ns_window, b"setToolbarStyle:", (ctypes.c_long, NS_WINDOW_TOOLBAR_STYLE_UNIFIED)
        )
        _send(None, ns_window, b"setTitleVisibility:", (ctypes.c_long, NS_WINDOW_TITLE_HIDDEN))
    except (OSError, AttributeError, TypeError, ValueError):
        return False
    return True


def traffic_lights_end(window: QWidget) -> float | None:
    """Where the traffic lights end, in points from the window's left edge; None if unknown."""
    try:
        ns_window = _ns_window(window)
        if ns_window is None:
            return None
        button = _send(
            _P, ns_window, b"standardWindowButton:", (ctypes.c_long, NS_WINDOW_ZOOM_BUTTON)
        )
        if not button:
            return None
        frame = _send(_CGRect, button, b"frame")  # in the title bar's coordinates
    except (OSError, AttributeError, TypeError, ValueError):
        return None
    return frame.x + frame.width  # type: ignore[attr-defined]


def set_title_bar_toolbar_visible(window: QWidget, visible: bool) -> None:
    """Show or hide the toolbar that makes the title bar tall. In full screen macOS moves it into
    a grey strip of its own above the window, so it is hidden there."""
    try:
        ns_window = _ns_window(window)
        if ns_window is None:
            return
        toolbar = _send(_P, ns_window, b"toolbar")
        if toolbar:
            _send(None, toolbar, b"setVisible:", (ctypes.c_bool, visible))  # type: ignore[arg-type]
    except (OSError, AttributeError, TypeError, ValueError):
        return
