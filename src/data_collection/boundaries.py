"""Download official neighborhood polygons and dissolve the study area.

The study polygon is the union of the configured official neighborhood
names. A place-name geocoder is not used.
"""

import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import geopandas as gpd
from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from gis.crs import crs_report
from utils.exceptions import ProjectError


def neighborhood_query_url(layer_url: str, name_field: str, names: tuple[str, ...]) -> str:
    """Build an ArcGIS GeoJSON query for the named neighborhoods."""
    quoted = ",".join("'" + name.replace("'", "''") + "'" for name in names)
    where = f"{name_field} IN ({quoted})"
    fields = ",".join((name_field, "NPU", "ACRES", "SQMILES", "FULLFIPS", "LOCALID"))
    query = urlencode(
        {
            "where": where,
            "outFields": fields,
            "outSR": "4326",
            "f": "geojson",
        }
    )
    return layer_url.rstrip("/") + "/query?" + query


def download_neighborhoods(
    layer_url: str,
    name_field: str,
    names: tuple[str, ...],
    user_agent: str,
    destination: Path,
    *,
    refresh: bool,
) -> dict[str, object]:
    """Download the selected neighborhood GeoJSON, or read the cached file."""
    if destination.is_file() and not refresh:
        parsed = json.loads(destination.read_text(encoding="utf-8"))
        if not isinstance(parsed, dict):
            raise ProjectError(f"Cached neighborhood file is not a GeoJSON object: {destination}")
        return parsed
    url = neighborhood_query_url(layer_url, name_field, names)
    request = Request(url, headers={"User-Agent": user_agent, "Accept": "application/geo+json"})
    try:
        with urlopen(request, timeout=90) as response:
            payload = response.read()
    except OSError as exc:
        raise ProjectError(f"Neighborhood download failed: {exc}") from exc
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ProjectError("Neighborhood service did not return JSON") from exc
    if not isinstance(parsed, dict) or parsed.get("type") != "FeatureCollection":
        message = parsed.get("error") if isinstance(parsed, dict) else None
        raise ProjectError(f"Neighborhood service did not return a FeatureCollection: {message}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    return parsed


def build_study_geometry(
    raw_geojson: dict[str, object],
    name_field: str,
    selected_names: tuple[str, ...],
) -> tuple[BaseGeometry, list[dict[str, object]]]:
    """Dissolve the selected official neighborhoods. Missing names are an error."""
    features = raw_geojson.get("features")
    if not isinstance(features, list) or not features:
        raise ProjectError("Neighborhood GeoJSON has no features")
    grouped: dict[str, list[BaseGeometry]] = {}
    properties: list[dict[str, object]] = []
    for feature in features:
        if not isinstance(feature, dict):
            raise ProjectError("Neighborhood feature is not an object")
        props = feature.get("properties")
        geometry = feature.get("geometry")
        if not isinstance(props, dict) or not isinstance(geometry, dict):
            raise ProjectError("Neighborhood feature is missing properties or geometry")
        name = props.get(name_field)
        if not isinstance(name, str) or name.strip() == "":
            raise ProjectError(f"Neighborhood feature has no {name_field}")
        grouped.setdefault(name, []).append(shape(geometry))
        properties.append(props)
    missing = [name for name in selected_names if name not in grouped]
    extra = sorted(set(grouped) - set(selected_names))
    if missing:
        raise ProjectError(f"Official neighborhoods missing from the download: {missing}")
    if extra:
        raise ProjectError(f"Download contained neighborhoods that were not selected: {extra}")
    parts: list[BaseGeometry] = []
    for name in selected_names:
        parts.extend(grouped[name])
    dissolved = unary_union(parts)
    if dissolved.geom_type not in {"Polygon", "MultiPolygon"} or dissolved.is_empty:
        raise ProjectError(f"Dissolved study area is {dissolved.geom_type}, not a polygon")
    return dissolved, properties


def measure_study_area(
    geometry: BaseGeometry,
    analysis_crs: str,
) -> dict[str, object]:
    """Measure area in the configured projected CRS and check the UTM zone."""
    report = crs_report(geometry, analysis_crs)
    frame = gpd.GeoDataFrame(geometry=[geometry], crs="EPSG:4326")
    projected = frame.to_crs(analysis_crs)
    area_m2 = float(projected.geometry.area.iloc[0])
    report["area_square_meters"] = area_m2
    report["area_square_kilometers"] = area_m2 / 1_000_000
    return report


def write_study_area(
    geometry: BaseGeometry,
    destination: Path,
    properties: dict[str, object],
) -> None:
    """Write one study-area feature in WGS 84 GeoJSON."""
    document = {
        "type": "FeatureCollection",
        "name": "study_area",
        "crs": {"type": "name", "properties": {"name": "EPSG:4326"}},
        "features": [
            {
                "type": "Feature",
                "properties": properties,
                "geometry": mapping(geometry),
            }
        ],
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(document, indent=2), encoding="utf-8")
