"""Projected CRS checks for the study area.

Zone selection uses the polygon centroid longitude. It is a lookup, not a
distance measurement. Area is calculated later in the selected projected CRS.
"""

from shapely.geometry.base import BaseGeometry


def utm_epsg(longitude: float, latitude: float) -> str:
    """Return the WGS 84 UTM EPSG code that contains this coordinate."""
    if not -180 <= longitude <= 180:
        raise ValueError(f"longitude {longitude} is outside the valid range")
    if not -90 <= latitude <= 90:
        raise ValueError(f"latitude {latitude} is outside the valid range")
    zone = int((longitude + 180) // 6) + 1
    zone = min(max(zone, 1), 60)
    base = 32600 if latitude >= 0 else 32700
    return f"EPSG:{base + zone}"


def crs_report(geometry: BaseGeometry, configured_epsg: str) -> dict[str, object]:
    """Check a configured projected CRS against the geometry's UTM zone."""
    if geometry.is_empty:
        raise ValueError("study geometry is empty")
    min_x, min_y, max_x, max_y = geometry.bounds
    centroid = geometry.centroid
    expected = utm_epsg(centroid.x, centroid.y)
    west_zone = utm_epsg(min_x, centroid.y)
    east_zone = utm_epsg(max_x, centroid.y)
    if configured_epsg != expected:
        raise ValueError(
            f"Configured analysis CRS {configured_epsg} does not match the "
            f"centroid UTM zone {expected} at longitude {centroid.x:.5f}"
        )
    return {
        "centroid_longitude": centroid.x,
        "centroid_latitude": centroid.y,
        "analysis_crs": expected,
        "spans_multiple_utm_zones": west_zone != east_zone,
        "west_utm_epsg": west_zone,
        "east_utm_epsg": east_zone,
    }
