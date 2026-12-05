from __future__ import annotations

from functools import cache

import pytest

from nightexpress.services.theme_catalog import ThemeCatalog
from nightexpress.views.theme import palette

DEFAULT_THEME = ThemeCatalog.load().default


@cache
def _default_stylesheet() -> str:
    return palette.build_stylesheet(DEFAULT_THEME)


@pytest.fixture(autouse=True)
def application_theme(qapp):
    """Every widget test sees the application as the user does: the default theme applied to
    the whole QApplication, as app.py does at start.

    Without it the look depended on the order of the tests: one that applied a theme (or
    switched to another) left it for all the tests after it, and the ones before ran unstyled.
    """
    if palette.current() != DEFAULT_THEME or qapp.styleSheet() != _default_stylesheet():
        palette.apply_theme(qapp, DEFAULT_THEME)
    yield
