"""views/mac_window.py: the Objective-C calls behind the title bar."""

from __future__ import annotations

import ctypes

from nightexpress.views.mac_window import _P, _CGRect, msg_send_name


def test_a_rect_comes_back_through_stret_on_intel_macs() -> None:
    """x86_64 returns an NSRect (32 bytes) through a hidden first argument: plain objc_msgSend
    would take it for the receiver and crash the app at start."""
    assert ctypes.sizeof(_CGRect) == 32
    assert msg_send_name(_CGRect, "x86_64") == "objc_msgSend_stret"
    assert msg_send_name(_CGRect, "arm64") == "objc_msgSend"  # arm64 has no _stret
    assert msg_send_name(_P, "x86_64") == "objc_msgSend"
    assert msg_send_name(None, "x86_64") == "objc_msgSend"
