from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from nightexpress.models.entities.search import SearchQuery
from nightexpress.services import project_search
from nightexpress.services.project_search import replace_on_disk, replaced_text, search_project


def test_search_uses_buffers_filters_words_and_utf16_columns(tmp_path: Path) -> None:
    source = tmp_path / "main.rs"
    source.write_text("outdated")
    (tmp_path / "Cargo.toml").write_text("sensor")
    result = search_project(
        tmp_path,
        SearchQuery("sensor", whole_word=True, include="*.rs"),
        {source: "// 😀 Sensor sensors\nlet sensor = 1;\n"},
    )
    assert result.count == 2 and len(result.files) == 1
    assert [(m.line, m.column) for m in result.files[0].matches] == [(1, 7), (2, 5)]
    assert replaced_text(result.files[0], r"new\name") == (
        "// 😀 new\\name sensors\nlet new\\name = 1;\n"
    )
    sensitive = search_project(tmp_path, SearchQuery("Sensor", case_sensitive=True))
    assert sensitive.count == 0


def test_search_skips_build_data_binary_large_files_and_links(tmp_path: Path) -> None:
    (tmp_path / "main.rs").write_text("needle")
    for folder in ("target", ".git", "node_modules"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "ignored.rs").write_text("needle")
    (tmp_path / "binary").write_bytes(b"needle\0")
    (tmp_path / "large.rs").write_text("needle" + "x" * project_search.MAX_EDITOR_FILE_BYTES)
    (tmp_path / "alias.rs").symlink_to(tmp_path / "main.rs")
    result = search_project(tmp_path, SearchQuery("needle", exclude="ignored*"))
    assert [f.path.name for f in result.files] == ["main.rs"]
    assert result.skipped == 3
    assert not search_project(tmp_path, SearchQuery("needle"), cancelled=lambda: True).files


def test_literal_search_and_replacement_preserve_crlf(tmp_path: Path) -> None:
    path = tmp_path / "main.rs"
    path.write_bytes(b"a.b\r\na.b\r\naxb\r\n")
    result = search_project(tmp_path, SearchQuery("a.b"))
    assert result.count == 2
    replaced = replace_on_disk(tmp_path, result.files, "new")
    assert (replaced.files, replaced.matches, replaced.error) == (1, 2, "")
    assert path.read_bytes() == b"new\r\nnew\r\naxb\r\n"


def test_replace_preflights_all_files_before_writing(tmp_path: Path) -> None:
    a, b = tmp_path / "a.rs", tmp_path / "b.rs"
    a.write_text("needle")
    b.write_text("needle")
    preview = search_project(tmp_path, SearchQuery("needle"))
    b.write_text("external change")
    result = replace_on_disk(tmp_path, preview.files, "new")
    assert result.files == 0 and "змінився після пошуку" in result.error
    assert a.read_text() == "needle" and b.read_text() == "external change"


def test_limits_are_reported_and_single_match_replacement_is_exact(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(project_search, "MAX_SEARCH_MATCHES", 2)
    path = tmp_path / "main.rs"
    path.write_text("one one one")
    result = search_project(tmp_path, SearchQuery("one"))
    assert result.truncated and result.count == 2
    first = result.files[0]
    assert replaced_text(replace(first, matches=(first.matches[1],)), "two") == "one two one"


def test_replace_cancellation_leaves_unvisited_files_alone(tmp_path: Path) -> None:
    path = tmp_path / "main.rs"
    path.write_text("needle")
    preview = search_project(tmp_path, SearchQuery("needle"))
    result = replace_on_disk(tmp_path, preview.files, "new", cancelled=lambda: True)
    assert result.cancelled and result.files == 0
    assert path.read_text() == "needle"


def test_file_limit_does_not_stop_matching_files_that_still_fit(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(project_search, "MAX_SEARCH_FILES", 2)
    monkeypatch.setattr(project_search, "MAX_SNAPSHOT_CHARS", 18)
    (tmp_path / "a.rs").write_text("needle_a__")  # 10 characters
    (tmp_path / "b.rs").write_text("needle")  # 6 more still fit into 18
    result = search_project(tmp_path, SearchQuery("needle"))
    assert [f.path.name for f in result.files] == ["a.rs", "b.rs"]
    assert result.truncated  # by the file limit
