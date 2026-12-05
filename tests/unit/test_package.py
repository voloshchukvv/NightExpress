import re

import nightexpress

# PEP 440 release with an optional pre-release: 0.1.0, 0.1.0b0, 1.2.3rc1.
VERSION_RE = re.compile(r"\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?")


def test_version_is_a_release_or_pre_release() -> None:
    assert VERSION_RE.fullmatch(nightexpress.__version__)
