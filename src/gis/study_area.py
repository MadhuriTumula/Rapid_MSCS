"""Read the study polygon saved by Phase 1."""

import json
from pathlib import Path

from shapely import make_valid
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from utils.exceptions import ProjectError


def read_study_geometry(path: Path | None) -> BaseGeometry:
    """Return the study polygon in EPSG:4326."""
    if path is None or not Path(path).is_file():
        raise ProjectError(f"Study area file was not found: {path}")
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    features = document.get("features") or []
    if not features:
        raise ProjectError(f"Study area file has no features: {path}")
    geometry = make_valid(shape(features[0]["geometry"]))
    if geometry.is_empty:
        raise ProjectError("Study area geometry is empty")
    return geometry
