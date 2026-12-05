"""Discover local workspace manifests without resolving or downloading dependencies.

Cargo remains responsible for build validation. Explicit members, globs, excludes, root
packages and local path dependencies are read directly, so opening an offline project never
needs a registry, Cargo.lock or an installed toolchain.
"""

from __future__ import annotations

import glob
import os
import tomllib
from pathlib import Path, PurePosixPath

from nightexpress.i18n import _
from nightexpress.models.entities.project import WorkspacePackage


class WorkspaceError(Exception):
    pass


def manifest(directory: Path) -> dict:
    try:
        doc = tomllib.loads((directory / "Cargo.toml").read_text(encoding="utf-8"))
        for section in ("package", "workspace", "target"):
            if section in doc and not isinstance(doc[section], dict):
                raise ValueError(f"{section} must be a table")
        workspace = doc.get("workspace", {})
        for key in ("members", "exclude", "default-members"):
            values = workspace.get(key, [])
            if not isinstance(values, list) or not all(isinstance(p, str) for p in values):
                raise ValueError(f"workspace.{key} must be an array of paths")
        tables = [doc, workspace, *doc.get("target", {}).values()]
        for table in tables:
            if not isinstance(table, dict):
                raise ValueError("target configuration must be a table")
            for key in ("dependencies", "dev-dependencies", "build-dependencies"):
                if key in table and not isinstance(table[key], dict):
                    raise ValueError(f"{key} must be a table")
        return doc
    except (OSError, ValueError) as exc:
        raise WorkspaceError(
            _("Не вдалося прочитати {path}: {error}").format(
                path=directory / "Cargo.toml", error=exc
            )
        ) from exc


def nearest_file(directory: Path, relative: PurePosixPath, top: Path | None) -> PurePosixPath:
    """``relative`` (``.cargo/config.toml``, ``rust-toolchain.toml``) as Cargo and rustup find
    it for ``directory``: in it, or in the nearest folder above it up to ``top`` (a workspace's
    root). The result is relative to ``directory``; ``relative`` itself when there is none."""
    start = directory.resolve()
    folder = start
    last = top.resolve() if top is not None else start
    while True:
        if (folder / relative).is_file():
            return PurePosixPath(Path(os.path.relpath(folder / relative, start)).as_posix())
        if folder == last or folder.parent == folder or not folder.is_relative_to(last):
            return relative
        folder = folder.parent


def workspace_root(directory: Path) -> Path | None:
    doc = manifest(directory)
    if isinstance(doc.get("workspace"), dict):
        return directory
    package = doc.get("package", {})
    explicit = package.get("workspace") if isinstance(package, dict) else None
    if isinstance(explicit, str):
        root = (directory / explicit).resolve()
        if isinstance(manifest(root).get("workspace"), dict):
            return root
        raise WorkspaceError(_("{path} не описує Cargo workspace.").format(path=root))
    for parent in directory.parents:
        if not (parent / "Cargo.toml").is_file():
            continue
        doc = manifest(parent)
        if isinstance(doc.get("workspace"), dict):
            return parent
    return None


def _paths(root: Path, patterns: list[str]) -> set[Path]:
    paths = set()
    for pattern in patterns:
        matches = {
            Path(path).resolve()
            # The root is a literal path: "[demo]" in a folder name is not a character class.
            for path in glob.glob(str(Path(glob.escape(str(root))) / pattern))
            if (Path(path) / "Cargo.toml").is_file()
        }
        if not matches:
            raise WorkspaceError(
                _("Пакет workspace не знайдено: {path}").format(path=root / pattern)
            )
        paths.update(matches)
    return paths


def _dependency_paths(doc: dict, directory: Path, shared: dict, root: Path) -> set[Path]:
    paths = set()
    tables = [doc, *doc.get("target", {}).values()]
    for table in tables:
        for key in ("dependencies", "dev-dependencies", "build-dependencies"):
            for name, dependency in table.get(key, {}).items():
                if not isinstance(dependency, dict):
                    continue
                base = directory
                if dependency.get("workspace") is True:
                    dependency = shared.get(name, {})
                    base = root
                if isinstance(dependency, dict) and isinstance(dependency.get("path"), str):
                    paths.add((base / dependency["path"]).resolve())
    return paths


def discover(directory: Path) -> tuple[Path | None, tuple[WorkspacePackage, ...]]:
    directory = directory.resolve()
    root = workspace_root(directory)
    if root is None:
        return None, ()
    doc = manifest(root)
    workspace = doc["workspace"]
    # As in Cargo: `exclude` entries are path prefixes, and a literal `members` entry wins.
    excluded = [(root / entry).resolve() for entry in workspace.get("exclude", [])]
    explicit = [
        (root / entry).resolve()
        for entry in workspace.get("members", [])
        if not glob.has_magic(entry)
    ]

    def under(path: Path, prefixes: list[Path]) -> bool:
        return any(path.is_relative_to(prefix) for prefix in prefixes)

    def is_excluded(path: Path) -> bool:
        return under(path, excluded) and not under(path, explicit)

    members = _paths(root, workspace.get("members", []))
    if isinstance(doc.get("package"), dict):
        members.add(root)
    shared = workspace.get("dependencies", {})
    pending = list(members)
    documents: dict[Path, dict] = {}
    while pending:
        path = pending.pop()
        if path in documents or is_excluded(path):
            continue
        current = manifest(path)
        if not isinstance(current.get("package", {}).get("name"), str):
            raise WorkspaceError(_("У {path} немає пакета Cargo.").format(path=path))
        documents[path] = current
        for dependency in _dependency_paths(current, path, shared, root):
            if dependency.is_relative_to(root) and dependency not in documents:
                pending.append(dependency)
    # Excluded packages nested under a workspace are valid standalone packages.
    if directory != root and directory not in documents:
        return None, ()
    defaults = (
        _paths(root, workspace["default-members"])
        if "default-members" in workspace
        else {root}
        if root in documents
        else set(documents)
    )
    packages = tuple(
        WorkspacePackage(
            current["package"]["name"],
            path,
            path in defaults,
            bool(current.get("bin"))
            or (
                current["package"].get("autobins", True)
                and ((path / "src/main.rs").is_file() or (path / "src/bin").is_dir())
            ),
        )
        for path, current in sorted(documents.items())
    )
    if not packages:
        raise WorkspaceError(_("Cargo workspace не містить пакетів."))
    return root, tuple(sorted(packages, key=lambda p: (not p.binary, not p.default, p.name)))
