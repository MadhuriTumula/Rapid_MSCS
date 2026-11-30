"""Read OpenStreetMap supermarket features from an Overpass response.

The parser keeps the geometry Overpass returned. It does not invent a point
when the element has no coordinates.
"""

import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from shapely.geometry import Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.validation import make_valid

from preprocessing.stores import StoreFeature, format_address
from utils.exceptions import ProjectError


def overpass_query(bounds: tuple[float, float, float, float], key: str, value: str) -> str:
    """Build a supermarket query for a west, south, east, north bounding box."""
    min_x, min_y, max_x, max_y = bounds
    if min_x >= max_x or min_y >= max_y:
        raise ProjectError("Overpass bounding box is empty")
    bbox = f"{min_y},{min_x},{max_y},{max_x}"
    escaped_key = key.replace('"', "")
    escaped_value = value.replace('"', "")
    return (
        "[out:json][timeout:90];\n"
        "(\n"
        f'  node["{escaped_key}"="{escaped_value}"]({bbox});\n'
        f'  way["{escaped_key}"="{escaped_value}"]({bbox});\n'
        f'  relation["{escaped_key}"="{escaped_value}"]({bbox});\n'
        ");\n"
        "out geom;\n"
    )


def download_overpass(
    url: str,
    query: str,
    user_agent: str,
    destination: Path,
    *,
    refresh: bool,
) -> dict[str, object]:
    """Download one Overpass response, or read the cached JSON."""
    if destination.is_file() and not refresh:
        return json.loads(destination.read_text(encoding="utf-8"))
    request = Request(
        url,
        data=urlencode({"data": query}).encode("utf-8"),
        headers={"User-Agent": user_agent, "Accept": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=120) as response:
            payload = response.read()
    except OSError as exc:
        raise ProjectError(f"Overpass request failed: {exc}") from exc
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ProjectError("Overpass did not return JSON") from exc
    if not isinstance(parsed, dict):
        raise ProjectError("Overpass JSON was not an object")
    if parsed.get("remark"):
        raise ProjectError(f"Overpass returned an error remark: {parsed['remark']}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    return parsed


def parse_store_elements(payload: dict[str, object]) -> list[StoreFeature]:
    """Turn Overpass elements into store features. Elements without coordinates are skipped."""
    elements = payload.get("elements")
    if not isinstance(elements, list):
        raise ProjectError("Overpass response has no elements list")
    features: list[StoreFeature] = []
    seen: set[tuple[str, str]] = set()
    for element in elements:
        if not isinstance(element, dict):
            continue
        parsed = _parse_element(element)
        if parsed is None:
            continue
        identity = (parsed.osm_type, parsed.osm_id)
        if identity in seen:
            continue
        seen.add(identity)
        features.append(parsed)
    return features


def _parse_element(element: dict[str, object]) -> StoreFeature | None:
    osm_type = element.get("type")
    osm_id = element.get("id")
    if osm_type not in {"node", "way", "relation"} or isinstance(osm_id, bool):
        return None
    if not isinstance(osm_id, int) or osm_id <= 0:
        return None
    tags = element.get("tags") if isinstance(element.get("tags"), dict) else {}
    string_tags = {
        str(key): value.strip()
        for key, value in tags.items()
        if isinstance(value, str) and value.strip()
    }
    geometry = _element_geometry(element)
    if geometry is None:
        return None
    return StoreFeature(
        osm_type=str(osm_type),
        osm_id=str(osm_id),
        name=_optional_tag(string_tags, "name"),
        brand=_optional_tag(string_tags, "brand"),
        operator=_optional_tag(string_tags, "operator"),
        address=format_address(string_tags),
        geometry=geometry,
    )


def _element_geometry(element: dict[str, object]) -> BaseGeometry | None:
    osm_type = element.get("type")
    if osm_type == "node" and isinstance(element.get("lon"), (int, float)) and isinstance(
        element.get("lat"), (int, float)
    ):
        return Point(float(element["lon"]), float(element["lat"]))
    raw_geometry = element.get("geometry")
    if osm_type == "way" and isinstance(raw_geometry, list):
        coordinates = _coordinate_list(raw_geometry)
        if len(coordinates) >= 4 and coordinates[0] == coordinates[-1]:
            polygon = Polygon(coordinates)
            if not polygon.is_valid:
                polygon = make_valid(polygon)
            if polygon.geom_type == "Polygon" and not polygon.is_empty:
                return polygon
        center = element.get("center")
        if isinstance(center, dict) and "lon" in center and "lat" in center:
            return Point(float(center["lon"]), float(center["lat"]))
        return None
    center = element.get("center")
    if isinstance(center, dict) and "lon" in center and "lat" in center:
        return Point(float(center["lon"]), float(center["lat"]))
    return None


def _coordinate_list(raw_geometry: list[object]) -> list[tuple[float, float]]:
    coordinates: list[tuple[float, float]] = []
    for point in raw_geometry:
        if not isinstance(point, dict):
            continue
        lon = point.get("lon")
        lat = point.get("lat")
        if isinstance(lon, (int, float)) and isinstance(lat, (int, float)):
            coordinates.append((float(lon), float(lat)))
    return coordinates


def _optional_tag(tags: dict[str, str], key: str) -> str | None:
    value = tags.get(key)
    if value is None or value.strip() == "":
        return None
    return value.strip()
