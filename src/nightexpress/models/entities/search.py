"""Immutable project search requests and snapshots shared with background jobs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SearchQuery:
    text: str
    case_sensitive: bool = False
    whole_word: bool = False
    include: str = ""
    exclude: str = ""


@dataclass(frozen=True)
class SearchMatch:
    start: int
    end: int
    line: int
    column: int
    preview: str


@dataclass(frozen=True)
class SearchFile:
    path: Path
    text: str
    matches: tuple[SearchMatch, ...]


@dataclass(frozen=True)
class SearchResult:
    root: Path
    query: SearchQuery
    files: tuple[SearchFile, ...] = ()
    truncated: bool = False
    skipped: int = 0

    @property
    def count(self) -> int:
        return sum(len(file.matches) for file in self.files)
