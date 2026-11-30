"""Project-root discovery and path checks."""

from pathlib import Path

from utils.exceptions import ConfigurationError, ProjectRootError


def find_project_root(start: Path | None = None) -> Path:
    """Walk upward from ``start`` until ``pyproject.toml`` and ``config/`` exist."""
    current = (start or Path.cwd()).resolve()
    search = (current, *current.parents)
    for candidate in search:
        if (candidate / "pyproject.toml").is_file() and (candidate / "config").is_dir():
            return candidate
    raise ProjectRootError(
        "Could not find the project root (pyproject.toml next to config/). "
        f"Started at {current}."
    )


def resolve_inside(project_root: Path, relative: str, *, where: str) -> Path:
    """Resolve a configured relative path and reject paths that leave the project."""
    if not isinstance(relative, str) or relative.strip() == "":
        raise ConfigurationError(f"{where} must be a non-empty relative path")
    raw = Path(relative)
    if raw.is_absolute() or ".." in raw.parts:
        raise ConfigurationError(
            f"{where} must stay inside the project and cannot be absolute: {relative}"
        )
    root = project_root.resolve()
    resolved = (root / raw).resolve()
    if resolved != root and root not in resolved.parents:
        raise ConfigurationError(f"{where} escapes the project root: {relative}")
    return resolved
