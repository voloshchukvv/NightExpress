from __future__ import annotations

from pathlib import Path

import pytest

from nightexpress.models.entities import UploadMethod
from nightexpress.services.cargo_workspace import discover
from nightexpress.services.project_config_repository import (
    MissingMetadataError,
    ProjectConfigRepository,
)
from nightexpress.services.rustfmt import project_edition


def package(root: Path, relative: str, name: str, *, binary: bool = True, extra: str = "") -> Path:
    path = root / relative
    (path / "src").mkdir(parents=True)
    (path / "src" / ("main.rs" if binary else "lib.rs")).write_text("// source\n")
    (path / "Cargo.toml").write_text(
        f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition.workspace = true\n' + extra
    )
    return path


def test_virtual_workspace_globs_excludes_path_dependencies_and_inherited_edition(tmp_path) -> None:
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["apps/*"]\nexclude = ["apps/ignored"]\n'
        'default-members = ["apps/firmware"]\n[workspace.package]\nedition = "2024"\n'
        '[workspace.dependencies]\nshared = { path = "shared" }\n'
    )
    firmware = package(
        tmp_path, "apps/firmware", "firmware", extra="[dependencies]\nshared.workspace = true\n"
    )
    package(tmp_path, "apps/other", "other")
    package(tmp_path, "apps/ignored", "ignored")
    package(tmp_path, "shared", "shared", binary=False)
    root, members = discover(tmp_path)
    assert root == tmp_path
    assert {m.name for m in members} == {"firmware", "other", "shared"}
    assert [m.name for m in members if m.default] == ["firmware"]
    assert project_edition(firmware) == "2024"
    repository = ProjectConfigRepository()
    before = (tmp_path / "Cargo.toml").read_bytes()
    with pytest.raises(MissingMetadataError):
        repository.read(tmp_path, firmware)
    repository.write_metadata(firmware, "stm32f103c6-minimal", UploadMethod.PROBE_RS)
    config = repository.read(tmp_path, firmware)
    assert config.name == "firmware" and config.path == firmware
    assert config.root_path == tmp_path and config.workspace_root == tmp_path
    assert config.elf_path("thumbv7m-none-eabi") == (
        tmp_path / "target/thumbv7m-none-eabi/release/firmware"
    )
    assert (tmp_path / "Cargo.toml").read_bytes() == before
    assert repository.read(firmware).workspace_root == tmp_path


def test_root_package_is_included_and_excluded_package_is_standalone(tmp_path) -> None:
    package(tmp_path, ".", "root", extra='[workspace]\nmembers = ["child"]\nexclude = ["other"]\n')
    package(tmp_path, "child", "child", binary=False)
    other = package(tmp_path, "other", "other")
    root, packages = discover(tmp_path)
    assert root == tmp_path and {p.name for p in packages} == {"root", "child"}
    assert discover(other) == (None, ())


def test_workspace_metadata_rejects_selection_outside_members(tmp_path) -> None:
    from nightexpress.services.project_config_repository import ProjectConfigError

    (tmp_path / "Cargo.toml").write_text('[workspace]\nmembers = ["firmware"]\n')
    package(tmp_path, "firmware", "firmware")
    with pytest.raises(ProjectConfigError, match="більше не входить"):
        ProjectConfigRepository().read(tmp_path, tmp_path / "elsewhere")


@pytest.mark.parametrize(
    "text",
    [
        '[workspace]\nmembers = "firmware"\n',
        "[workspace]\nmembers = []\ndependencies = 42\n",
    ],
)
def test_malformed_workspace_reports_configuration_error(tmp_path, text):
    from nightexpress.services.project_config_repository import ProjectConfigError

    (tmp_path / "Cargo.toml").write_text(text)
    with pytest.raises(ProjectConfigError, match="Не вдалося прочитати"):
        ProjectConfigRepository().read(tmp_path)


def test_exclude_is_a_path_prefix_and_a_literal_member_overrides_it(tmp_path) -> None:
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["app", "vendor/kept"]\nexclude = ["vendor"]\n'
        '[workspace.package]\nedition = "2021"\n'
    )
    package(
        tmp_path,
        "app",
        "app",
        extra='[dependencies]\nfoo = { path = "../vendor/foo" }\n',
    )
    package(tmp_path, "vendor/foo", "foo", binary=False)
    package(tmp_path, "vendor/kept", "kept", binary=False)
    root, members = discover(tmp_path)
    assert root == tmp_path
    # Cargo itself: `cargo metadata --no-deps` lists app and kept, not the excluded foo.
    assert {m.name for m in members} == {"app", "kept"}
    assert discover(tmp_path / "vendor/foo") == (None, ())


def test_a_workspace_in_a_folder_with_glob_characters(tmp_path) -> None:
    root = tmp_path / "[demo] *?"
    root.mkdir()
    (root / "Cargo.toml").write_text('[workspace]\nmembers = ["app", "crates/*"]\n')
    package(root, "app", "app")
    package(root, "crates/lib", "lib", binary=False)
    found, members = discover(root)
    assert found == root.resolve()
    assert {m.name for m in members} == {"app", "lib"}
