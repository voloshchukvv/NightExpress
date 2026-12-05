"""Help → Guide: articles on wiring the programmers to the boards, debugging, logs, modules and
what to do when something fails; a list with a search on the left, the article on the right.

The articles are Markdown files in ``resources/help/<language>/<id>.md`` (the first ``#``
heading is the title); a language without its own copy of an article shows the English one.
They link to each other with ``help:<id>``; other links open in the browser.

Each reader sees the article for their own system (see :func:`for_system`):

    <!-- only: windows -->            lines up to "<!-- end -->" only on Windows;
    - Install the WinUSB driver.      "mac", "windows", "linux", several separated by commas
    <!-- end -->

    <kbd>Ctrl+B</kbd>                 a shortcut in Qt's notation: ⌘B on macOS, Ctrl+B elsewhere
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from importlib import resources
from importlib.resources.abc import Traversable

from mistune import HTMLRenderer, create_markdown
from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from nightexpress import i18n, system
from nightexpress.i18n import N_, _, live
from nightexpress.views.formatting import native_shortcut
from nightexpress.views.icons import icon
from nightexpress.views.theme import palette
from nightexpress.views.widgets import tool_button

# The order of the list: (article id, icon).
ARTICLES = (
    ("getting_started", "lightbulb"),
    ("stlink", "usb"),
    ("usb_ttl", "square-terminal"),
    ("usb_dfu", "download"),
    ("boards", "cpu"),
    ("debugging", "bug"),
    ("logs", "file-text"),
    ("modules", "plus"),
    ("troubleshooting", "triangle-alert"),
)
FALLBACK_LANGUAGES = ("en", "uk")
_ONLY_RE = re.compile(r"<!--\s*only:\s*(?P<systems>[^>]*?)\s*-->")
_END_RE = re.compile(r"<!--\s*end\s*-->")
_KBD_RE = re.compile(r"<kbd>(?P<keys>[^<]+)</kbd>")
ID_ROLE = Qt.ItemDataRole.UserRole
LIST_WIDTH = 250


class _Renderer(HTMLRenderer):
    def sanitize_url(self, url: str) -> str:
        # mistune turns unknown schemes into "#harmful-link"; ours leads to another article.
        return url if url.startswith("help:") else super().sanitize_url(url)


_MARKDOWN = create_markdown(renderer=_Renderer(), plugins=["table"])


@dataclass(frozen=True)
class Article:
    id: str
    icon: str
    title: str
    text: str  # Markdown

    def matches(self, needle: str) -> bool:
        return needle in self.title.casefold() or needle in self.text.casefold()


class HelpMarkupError(ValueError):
    """An ``only`` block that is unknown, nested or never closed (caught by the tests)."""


def for_system(
    text: str, os: str = system.CURRENT, shortcut: Callable[[str], str] = native_shortcut
) -> str:
    """``text`` with only the blocks meant for ``os`` and every ``<kbd>`` written as it writes
    shortcuts. The marker lines go away, so a block may sit inside a list or a table."""
    lines: list[str] = []
    wanted: set[str] | None = None  # inside a block: the systems it is for
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if match := _ONLY_RE.fullmatch(stripped):
            systems = {name.strip() for name in match["systems"].split(",")}
            if wanted is not None or not systems or not systems <= set(system.ALL):
                raise HelpMarkupError(f"line {number}: {stripped}")
            wanted = systems
        elif _END_RE.fullmatch(stripped):
            if wanted is None:
                raise HelpMarkupError(f"line {number}: {stripped} without <!-- only: … -->")
            wanted = None
        elif wanted is None or os in wanted:
            lines.append(line)
    if wanted is not None:
        raise HelpMarkupError("<!-- only: … --> without <!-- end -->")
    return _KBD_RE.sub(lambda match: shortcut(match["keys"]), "\n".join(lines))


def load_articles(
    language: str, root: Traversable | None = None, os: str = system.CURRENT
) -> list[Article]:
    """The articles in ``language`` for the system ``os``, each one in English (or Ukrainian)
    where it is missing."""
    root = root or resources.files("nightexpress") / "resources" / "help"
    articles = []
    for article_id, icon_name in ARTICLES:
        for code in (language, *FALLBACK_LANGUAGES):
            source = root / code / f"{article_id}.md"
            if source.is_file():
                text = for_system(source.read_text(encoding="utf-8"), os)
                break
        else:
            continue
        first, _newline, body = text.partition("\n")
        title = first.removeprefix("# ").strip() if first.startswith("# ") else article_id
        articles.append(Article(article_id, icon_name, title, body.strip()))
    return articles


def article_html(article: Article) -> str:
    """The article as rich text QTextBrowser can show, in the colours of the theme."""
    style = f"""
        body {{ color: {palette.TEXT}; }}
        h1 {{ font-size: 20px; margin: 0 0 10px 0; }}
        h2 {{ font-size: 16px; margin: 18px 0 6px 0; }}
        h3 {{ font-size: 14px; margin: 14px 0 4px 0; }}
        p, li {{ line-height: 145%; }}
        code {{ font-family: Menlo, Consolas, monospace; color: {palette.ACCENT_BRIGHT}; }}
        pre {{ background: {palette.SURFACE}; padding: 8px; }}
        a {{ color: {palette.ACCENT_BRIGHT}; }}
        th {{ text-align: left; color: {palette.TEXT_MUTED}; padding: 4px 14px 4px 0; }}
        td {{ padding: 4px 14px 4px 0; vertical-align: top; }}
        blockquote {{ color: {palette.TEXT_MUTED}; margin-left: 10px; }}
    """
    body = _MARKDOWN(f"# {article.title}\n\n{article.text}")
    return f"<html><head><style>{style}</style></head><body>{body}</body></html>"


class HelpDialog(QDialog):
    article_shown = Signal(str)  # article id

    def __init__(self, parent: QWidget | None = None, article_id: str | None = None) -> None:
        super().__init__(parent)
        live(self.setWindowTitle, N_("Довідка"))
        self.resize(980, 680)
        self.articles = load_articles(i18n.current())

        # On macOS the dialog is a sheet without a title bar: the title and the close button
        # are its own (as in the keyboard shortcuts).
        title = QLabel(_("Довідка"), self)
        title.setObjectName("panelTitle")
        self.close_button = tool_button("x", N_("Закрити"), self)
        self.close_button.clicked.connect(self.reject)
        head = QHBoxLayout()
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.close_button)

        self.search = QLineEdit(self)
        self.search.setObjectName("shortcutSearch")
        live(self.search.setPlaceholderText, N_("Пошук у довідці"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(
            icon("search", palette.TEXT_MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._filter)
        self.list = QListWidget(self)
        self.list.setObjectName("helpList")
        self.list.setWordWrap(True)  # long titles take two lines rather than scroll sideways
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for article in self.articles:
            item = QListWidgetItem(icon(article.icon, palette.TEXT_MUTED), article.title)
            item.setData(ID_ROLE, article.id)
            self.list.addItem(item)
        self.list.currentItemChanged.connect(self._on_current_changed)
        self.empty = QLabel(self)
        live(self.empty.setText, N_("Нічого не знайдено"))
        self.empty.setObjectName("mutedText")
        self.empty.hide()
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(self.search)
        left.addWidget(self.list, 1)
        left.addWidget(self.empty)
        side = QWidget(self)
        side.setFixedWidth(LIST_WIDTH)
        side.setLayout(left)

        self.text = QTextBrowser(self)
        self.text.setObjectName("helpText")
        self.text.setOpenLinks(False)
        self.text.anchorClicked.connect(self._on_link)

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addWidget(side)
        body.addWidget(self.text, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 14, 16)
        layout.setSpacing(12)
        layout.addLayout(head)
        layout.addLayout(body, 1)

        self.show_article(article_id or ARTICLES[0][0])
        self.search.setFocus()

    @property
    def current_id(self) -> str | None:
        item = self.list.currentItem()
        return item.data(ID_ROLE) if item is not None else None

    def show_article(self, article_id: str) -> bool:
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(ID_ROLE) == article_id:
                item.setHidden(False)
                self.list.setCurrentItem(item)
                return True
        return False

    def _on_current_changed(self, current: QListWidgetItem | None, _previous: object) -> None:
        if current is None:
            return
        article = next(a for a in self.articles if a.id == current.data(ID_ROLE))
        self.text.setHtml(article_html(article))
        self.article_shown.emit(article.id)

    def _on_link(self, url: QUrl) -> None:
        if url.scheme() == "help":
            self.search.clear()
            self.show_article(url.path() or url.host())
        elif url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)

    def _filter(self, text: str) -> None:
        needle = text.strip().casefold()
        first_shown: QListWidgetItem | None = None
        for row in range(self.list.count()):
            item = self.list.item(row)
            article = next(a for a in self.articles if a.id == item.data(ID_ROLE))
            hidden = bool(needle) and not article.matches(needle)
            item.setHidden(hidden)
            if not hidden and first_shown is None:
                first_shown = item
        self.empty.setVisible(first_shown is None)
        current = self.list.currentItem()
        if first_shown is not None and (current is None or current.isHidden()):
            self.list.setCurrentItem(first_shown)
