"""Path containment tests."""

from pathlib import Path

import pytest

from utils.exceptions import ConfigurationError, ProjectRootError
from utils.paths import find_project_root, resolve_inside

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_find_project_root_from_nested_directory() -> None:
    assert find_project_root(PROJECT_ROOT / "src" / "utils") == PROJECT_ROOT


def test_find_project_root_rejects_unrelated_directory(tmp_path: Path) -> None:
    with pytest.raises(ProjectRootError, match="project root"):
        find_project_root(tmp_path)


def test_resolve_inside_keeps_a_relative_path(tmp_path: Path) -> None:
    resolved = resolve_inside(tmp_path, "data/raw/stores/stores.csv", where="example")
    assert resolved == (tmp_path / "data/raw/stores/stores.csv").resolve()


def test_resolve_inside_rejects_parent_and_absolute_paths(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="cannot be absolute"):
        resolve_inside(tmp_path, "../outside.geojson", where="boundary_relative_path")
    with pytest.raises(ConfigurationError, match="cannot be absolute"):
        resolve_inside(tmp_path, str(tmp_path / "boundary.geojson"), where="boundary_relative_path")
