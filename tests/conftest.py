"""Shared fixtures for Phase 0 tests."""

import shutil
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project_copy(tmp_path: Path) -> Path:
    """Copy the real config directory into a temporary project root."""
    root = tmp_path / "proj"
    shutil.copytree(PROJECT_ROOT / "config", root / "config")
    return root
