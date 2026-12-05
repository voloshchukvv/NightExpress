"""Bounded, cancellable literal search and conflict-aware replacement of UTF-8 files.

No widgets or editor objects enter this module: callers supply immutable buffer snapshots.
Offsets are Python character indices; navigation columns are Monaco's UTF-16 columns.
"""

from __future__ import annotations

import fnmatch
import os
import re
from bisect import bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from nightexpress.i18n import _
from nightexpress.models.entities.search import SearchFile, SearchMatch, SearchQuery, SearchResult
from nightexpress.services.file_service import MAX_EDITOR_FILE_BYTES, FileService, FileServiceError

IGNORED_DIRECTORIES = frozenset(
    {".git", ".hg", ".svn", "target", "node_modules", ".venv", "__pycache__"}
)
MAX_SEARCH_FILES = 10_000
MAX_SEARCH_MATCHES = 10_000
MAX_SNAPSHOT_CHARS = 16 * 1024 * 1024


def _patterns(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _matches_glob(relative: str, patterns: Sequence[str]) -> bool:
    return any(
        fnmatch.fnmatchcase(relative, pattern)
        or fnmatch.fnmatchcase(relative.rsplit("/", 1)[-1], pattern)
        for pattern in patterns
    )


def _inside(path: Path, root: Path) -> bool:
    try:
        return not path.is_symlink() and path.resolve().is_relative_to(root)
    except (OSError, RuntimeError):
        return False


def search_project(
    root: Path,
    query: SearchQuery,
    buffers: Mapping[Path, str] | None = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> SearchResult:
    root = root.resolve()
    buffers = buffers or {}
    if not query.text:
        return SearchResult(root, query)
    expression = re.escape(query.text)
    if query.whole_word:
        expression = rf"(?<!\w){expression}(?!\w)"
    pattern = re.compile(expression, 0 if query.case_sensitive else re.IGNORECASE)
    include, exclude = _patterns(query.include), _patterns(query.exclude)
    paths: set[Path] = set()
    truncated = False
    for directory, folders, names in os.walk(root, followlinks=False):
        if cancelled():
            return SearchResult(root, query)
        folders[:] = sorted(
            name
            for name in folders
            if name not in IGNORED_DIRECTORIES and not (Path(directory) / name).is_symlink()
        )
        for name in sorted(names):
            candidate = Path(directory) / name
            relative = candidate.relative_to(root).as_posix()
            if (include and not _matches_glob(relative, include)) or _matches_glob(
                relative, exclude
            ):
                continue
            paths.add(candidate)
            if len(paths) >= MAX_SEARCH_FILES:
                truncated = True
                break
        if truncated:
            break
    # A buffer may have been deleted on disk while it is still open in the editor.
    paths.update(path for path in buffers if path.is_relative_to(root))
    files: list[SearchFile] = []
    count = chars = skipped = 0
    service = FileService()
    for path in sorted(paths):
        if cancelled():
            return SearchResult(root, query)
        relative = path.relative_to(root).as_posix()
        if (include and not _matches_glob(relative, include)) or _matches_glob(relative, exclude):
            continue
        if any(part in IGNORED_DIRECTORIES for part in path.relative_to(root).parts[:-1]):
            continue
        if not _inside(path, root):
            skipped += 1
            continue
        try:
            text = buffers[path] if path in buffers else service.read_text(path)
        except FileServiceError:
            skipped += 1
            continue
        if "\0" in text or len(text) > MAX_EDITOR_FILE_BYTES:
            skipped += 1
            continue
        matches = []
        line_starts: list[int] | None = None
        limit_reached = False
        for match in pattern.finditer(text):
            if cancelled():
                return SearchResult(root, query)
            if count >= MAX_SEARCH_MATCHES or chars + len(text) > MAX_SNAPSHOT_CHARS:
                truncated = limit_reached = True
                break
            if line_starts is None:
                line_starts = [0, *(m.end() for m in re.finditer("\n", text))]
            line_index = bisect_right(line_starts, match.start()) - 1
            start = line_starts[line_index]
            end = text.find("\n", match.start())
            end = len(text) if end < 0 else end
            preview_start = max(start, match.start() - 80)
            preview = text[preview_start : min(end, preview_start + 240)].strip("\r")
            column = len(text[start : match.start()].encode("utf-16-le")) // 2 + 1
            matches.append(SearchMatch(match.start(), match.end(), line_index + 1, column, preview))
            count += 1
        if matches:
            files.append(SearchFile(path, text, tuple(matches)))
            chars += len(text)
        if limit_reached:
            break
    return SearchResult(root, query, tuple(files), truncated, skipped)


def replaced_text(file: SearchFile, replacement: str) -> str:
    """Apply the preview's exact matches; replacement is literal, including backslashes."""
    parts = []
    previous = 0
    for match in file.matches:
        parts.extend((file.text[previous : match.start], replacement))
        previous = match.end
    parts.append(file.text[previous:])
    return "".join(parts)


@dataclass(frozen=True)
class ReplaceResult:
    files: int = 0
    matches: int = 0
    error: str = ""
    cancelled: bool = False


def replace_on_disk(
    root: Path,
    files: Sequence[SearchFile],
    replacement: str,
    cancelled: Callable[[], bool] = lambda: False,
) -> ReplaceResult:
    """Preflight every snapshot, then atomically save each file, rechecking before its write.

    A later I/O failure can leave a partial operation; report precisely what was saved.
    The caller keeps open documents in the editor so their replacements remain undoable.
    """
    service = FileService()
    written = matches = 0

    def check(file: SearchFile) -> None:
        if not _inside(file.path, root.resolve()) or service.read_text(file.path) != file.text:
            raise FileServiceError(
                _("{path} змінився після пошуку. Запустіть пошук знову.").format(path=file.path)
            )

    try:
        for file in files:
            if cancelled():
                return ReplaceResult(written, matches, cancelled=True)
            check(file)
        for file in files:
            if cancelled():
                return ReplaceResult(written, matches, cancelled=True)
            check(file)
            text = replaced_text(file, replacement)
            if text != file.text:
                service.write_text_atomic(file.path, text)
                written += 1
                matches += len(file.matches)
    except FileServiceError as exc:
        return ReplaceResult(written, matches, str(exc))
    return ReplaceResult(written, matches)
