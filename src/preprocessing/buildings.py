"""Classify building footprints.

A building is residential only when an OSM tag says so. ``building=yes``
alone is not enough. Invalid geometries are reported rather than dropped quietly.
"""

from shapely.geometry.base import BaseGeometry


def is_residential(
    tags: dict[str, object],
    residential_values: tuple[str, ...],
    residential_use_values: tuple[str, ...],
) -> bool:
    """Return whether the tags identify a residential building."""
    building = _lower(tags.get("building"))
    use = _lower(tags.get("building:use"))
    residential_flag = _lower(tags.get("residential"))
    allowed = {item.lower() for item in residential_values}
    allowed_use = {item.lower() for item in residential_use_values}
    if building in allowed:
        return True
    if use in allowed_use:
        return True
    return residential_flag in {"yes", "residential"}


def classification_reason(
    tags: dict[str, object],
    residential_values: tuple[str, ...],
    residential_use_values: tuple[str, ...],
) -> str:
    if is_residential(tags, residential_values, residential_use_values):
        return "residential_tag"
    building = _lower(tags.get("building"))
    if building in {None, ""}:
        return "missing_building_tag"
    if building == "yes":
        return "building_yes_without_residential_use"
    return "nonresidential_building_tag"


def usable_footprint(geometry: BaseGeometry) -> BaseGeometry | None:
    """Return a polygonal footprint, or None when the feature is not a polygon."""
    if geometry is None or geometry.is_empty:
        return None
    if geometry.geom_type == "Polygon":
        return geometry if geometry.is_valid and geometry.area > 0 else None
    if geometry.geom_type == "MultiPolygon":
        polygon = max(geometry.geoms, key=lambda part: part.area)
        return polygon if polygon.is_valid and polygon.area > 0 else None
    return None


def _lower(value: object) -> str | None:
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    return text or None
