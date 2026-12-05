"""Help → the articles: every one in Ukrainian and English, links between them, the search,
and the menu items, toasts and the Target panel opening the right one."""

from __future__ import annotations

import re
from importlib import resources

import pytest
from PySide6.QtCore import QUrl

from nightexpress import i18n, system
from nightexpress.views.dialogs.help_dialog import (
    ARTICLES,
    ID_ROLE,
    HelpDialog,
    HelpMarkupError,
    for_system,
    load_articles,
)
from nightexpress.views.main_window import MainWindow

pytestmark = pytest.mark.ui

HELP = resources.files("nightexpress") / "resources" / "help"
IDS = [article_id for article_id, _icon in ARTICLES]


@pytest.mark.parametrize("language", ["uk", "en", "pl", "pt_BR", "zh_CN"])
def test_every_article_is_written_in_ukrainian_and_english(language: str) -> None:
    for article_id in IDS:
        text = (HELP / language / f"{article_id}.md").read_text(encoding="utf-8")
        assert text.startswith("# "), article_id


@pytest.mark.parametrize("language", ["uk", "en", "pl", "pt_BR", "zh_CN"])
def test_links_between_articles_lead_somewhere(language: str) -> None:
    for article in load_articles(language):
        for target in re.findall(r"\]\(help:(\w+)\)", article.text):
            assert target in IDS, f"{language}/{article.id}.md links to {target}"


def test_a_language_without_its_own_articles_shows_the_english_ones() -> None:
    titles = [article.title for article in load_articles("de")]
    assert titles == [article.title for article in load_articles("en")]
    assert titles[0] == "Getting started"


def test_the_dialog_opens_at_an_article_and_follows_links(qtbot) -> None:
    dialog = HelpDialog(None, "stlink")
    qtbot.addWidget(dialog)
    assert dialog.current_id == "stlink"
    assert "SWDIO" in dialog.text.toPlainText()
    dialog.text.anchorClicked.emit(QUrl("help:boards"))
    assert dialog.current_id == "boards"


def test_the_search_looks_into_the_texts(qtbot) -> None:
    dialog = HelpDialog(None)
    qtbot.addWidget(dialog)
    dialog.search.setText("dfu-util")  # in the texts, not in the titles
    shown = [
        dialog.list.item(row).data(ID_ROLE)
        for row in range(dialog.list.count())
        if not dialog.list.item(row).isHidden()
    ]
    assert "usb_dfu" in shown and "debugging" not in shown
    assert dialog.current_id in shown
    dialog.search.setText("щось-чого-немає")
    assert not dialog.empty.isHidden()


def test_the_help_menu_and_the_topics_open_the_dialog(qtbot, dispose) -> None:
    window = MainWindow("NightExpress", "0.1.0")
    dispose(window)
    window.actions_by_name["help"].trigger()
    assert window.help_dialog is not None and window.help_dialog.current_id == IDS[0]
    window.show_help("usb_ttl")  # e.g. a toast's "How to connect a USB-TTL adapter"
    assert window.help_dialog.current_id == "usb_ttl"
    window.help_dialog.reject()


def test_titles_follow_the_language(qtbot) -> None:
    i18n.switch("en")
    try:
        dialog = HelpDialog(None)
        qtbot.addWidget(dialog)
        assert dialog.list.item(0).text() == "Getting started"
    finally:
        i18n.switch("uk")


def test_links_to_articles_survive_the_markdown_renderer(qtbot) -> None:
    """mistune turns unknown schemes into "#harmful-link": help: must get through."""
    from nightexpress.views.dialogs.help_dialog import Article, article_html

    html = article_html(Article("x", "info", "X", "[a](help:boards) [b](javascript:alert(1))"))
    assert 'href="help:boards"' in html and "javascript" not in html


LANGUAGES = ["uk", "en", "pl", "pt_BR", "zh_CN"]


def _keys(sequence: str) -> str:
    return f"[{sequence}]"


def test_only_blocks_keep_the_lines_of_one_system() -> None:
    text = """a
<!-- only: windows -->
win
<!-- end -->
<!-- only: mac, linux -->
unix
<!-- end -->
z"""
    assert for_system(text, system.WINDOWS) == "a\nwin\nz"
    assert for_system(text, system.MAC) == "a\nunix\nz"
    assert for_system(text, system.LINUX) == "a\nunix\nz"


def test_kbd_is_written_the_way_the_system_writes_shortcuts() -> None:
    assert for_system("**Build** (<kbd>Ctrl+B</kbd>)", shortcut=_keys) == "**Build** ([Ctrl+B])"


@pytest.mark.parametrize(
    "text",
    [
        "<!-- only: windows -->\nx",  # never closed
        "x\n<!-- end -->",  # closes nothing
        "<!-- only: windows -->\n<!-- only: mac -->\n<!-- end -->",  # nested
        "<!-- only: macos -->\nx\n<!-- end -->",  # unknown system
    ],
)
def test_broken_markup_is_an_error(text: str) -> None:
    with pytest.raises(HelpMarkupError):
        for_system(text)


@pytest.mark.parametrize("os", system.ALL)
@pytest.mark.parametrize("language", LANGUAGES)
def test_every_article_reads_cleanly_on_every_system(language: str, os: str) -> None:
    """No markers or Mac key glyphs written by hand are left for the reader."""
    for article_id in IDS:
        source = (HELP / language / f"{article_id}.md").read_text(encoding="utf-8")
        assert not re.search("[⌘⇧⌥⌃]", source), f"{language}/{article_id}.md: use <kbd>"
        text = for_system(source, os, _keys)
        assert "<!--" not in text and "<kbd>" not in text, f"{language}/{article_id}.md"


@pytest.mark.parametrize("language", LANGUAGES)
def test_each_system_sees_its_own_instructions(language: str) -> None:
    def dfu(os: str) -> str:
        return next(a.text for a in load_articles(language, os=os) if a.id == "usb_dfu")

    assert "brew install" in dfu(system.MAC) and "Zadig" not in dfu(system.MAC)
    assert "Zadig" in dfu(system.WINDOWS) and "brew" not in dfu(system.WINDOWS)
    assert "apt install" in dfu(system.LINUX) and "Zadig" not in dfu(system.LINUX)


@pytest.mark.parametrize("language", LANGUAGES)
def test_languages_mark_the_same_blocks(language: str) -> None:
    """A translation keeps the system blocks of the English article."""
    for article_id in IDS:
        english = (HELP / "en" / f"{article_id}.md").read_text(encoding="utf-8")
        other = (HELP / language / f"{article_id}.md").read_text(encoding="utf-8")
        blocks = re.compile(r"<!--\s*only:[^>]*-->|<kbd>[^<]+</kbd>")
        assert blocks.findall(other) == blocks.findall(english), f"{language}/{article_id}.md"
