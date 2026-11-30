"""Map of network service areas and unserved households."""

from pathlib import Path

import folium
import geopandas as gpd
import pandas as pd
from folium.plugins import FastMarkerCluster
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry


def write_service_map(
    service_areas: gpd.GeoDataFrame,
    stores: pd.DataFrame,
    unserved: pd.DataFrame,
    study: BaseGeometry,
    destination: Path,
) -> None:
    """Draw road-network service areas. Unserved households stay visible."""
    centroid = study.centroid
    canvas = folium.Map(location=[centroid.y, centroid.x], zoom_start=13, tiles="OpenStreetMap")
    if not service_areas.empty:
        folium.GeoJson(
            service_areas,
            name="Network service areas",
            style_function=_style,
            tooltip=folium.GeoJsonTooltip(
                fields=["store_name", "threshold_minutes", "households_within_threshold", "method"],
                aliases=["Store", "Minutes", "Households within threshold", "Method"],
            ),
        ).add_to(canvas)
    folium.GeoJson(
        mapping(study),
        name="Study area",
        style_function=lambda _feature: {"color": "#111111", "weight": 2, "fillOpacity": 0},
    ).add_to(canvas)
    for _, store in stores.iterrows():
        folium.CircleMarker(
            location=[float(store["latitude"]), float(store["longitude"])],
            radius=6,
            color="#7b241c",
            fill=True,
            tooltip=str(store.get("name") or store.get("store_id")),
        ).add_to(canvas)
    if not unserved.empty:
        locations = unserved[["latitude", "longitude"]].astype(float).values.tolist()
        FastMarkerCluster(locations, name="Unserved households").add_to(canvas)
    folium.LayerControl().add_to(canvas)
    _legend(
        canvas,
        "Shaded areas buffer the driving edges reachable within each time threshold. "
        "They are not circles around stores. Travel time is an estimate from edge length "
        "and speed, not a traffic observation. Red clusters are households the assignment "
        "left unserved.",
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(destination)


def _style(feature: dict) -> dict:
    properties = feature.get("properties") or {}
    return {
        "color": properties.get("color") or "#1b4f72",
        "weight": 1,
        "fillColor": properties.get("color") or "#1b4f72",
        "fillOpacity": float(properties.get("fill_opacity") or 0.2),
    }


def _legend(canvas, text: str) -> None:
    escaped = text.replace("&", "&amp;").replace("<", "&lt;")
    canvas.get_root().html.add_child(
        folium.Element(
            "<div style='position:fixed;bottom:24px;left:24px;z-index:9999;"
            "background:white;padding:8px 12px;border:1px solid #ccc;max-width:440px;"
            f"font-size:13px'>{escaped}</div>"
        )
    )
