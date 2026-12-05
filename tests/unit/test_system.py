"""nightexpress.system: which operating system the app runs on."""

from __future__ import annotations

import sys

from nightexpress import system


def test_sys_platform_names_map_to_three_systems() -> None:
    assert system.system_of("darwin") == system.MAC
    assert system.system_of("win32") == system.WINDOWS
    assert system.system_of("cygwin") == system.LINUX  # a Unix userland
    assert system.system_of("linux") == system.LINUX
    assert system.system_of("freebsd14") == system.LINUX


def test_the_current_system_is_one_of_them() -> None:
    assert system.system_of(sys.platform) == system.CURRENT
    assert system.CURRENT in system.ALL
    assert system.IS_MAC + system.IS_WINDOWS <= 1


def test_windows_device_names() -> None:
    for name in ("con", "CON", "nul.rs", "aux.tar.gz", "com1", "LPT9.txt", "prn .md"):
        assert system.windows_device_name(name), name
    for name in ("console", "com0", "com10", "auxiliary.rs", "my_con.rs", ".con", ""):
        assert not system.windows_device_name(name), name
