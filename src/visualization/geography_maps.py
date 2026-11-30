"""Folium maps for the Phase 2 road network and block-group demographics."""

import json
from pathlib import Path

import folium
import osmnx as ox
from shapely.geometry import mapping, shape


def write_demographic_map(block_groups, study_area, destination: Path) -> None:
    """Color block groups by ACS household estimate. Missing values stay gray."""
    centroid = study_area.centroid
    canvas = folium.Map(location=[centroid.y, centroid.x], zoom_start=13, tiles="OpenStreetMap")
    value_column = "B11001_E001_parsed"
    values = []
    if value_column in block_groups.columns:
        values = [item for item in block_groups[value_column].tolist() if item is not None and item == item]
    maximum = max(values) if values else 1

    def style(feature):
        properties = feature.get("properties") or {}
        estimate = properties.get(value_column)
        if estimate is None:
            return {"color": "#666666", "weight": 1, "fillColor": "#b0b0b0", "fillOpacity": 0.45}
        shade = int(255 - 180 * (float(estimate) / maximum))
        return {
            "color": "#1f4e79",
            "weight": 1,
            "fillColor": f"#{shade:02x}{80:02x}{40:02x}",
            "fillOpacity": 0.55,
        }

    folium.GeoJson(
        json.loads(block_groups.to_json()),
        name="Block groups",
        style_function=style,
        tooltip=folium.GeoJsonTooltip(
            fields=["block_group_geoid", "acs_join_status"],
            aliases=["Block group", "ACS join"],
        ),
    ).add_to(canvas)
    folium.GeoJson(
        mapping(study_area),
        name="Study area",
        style_function=lambda _feature: {"color": "#111111", "weight": 2, "fillOpacity": 0},
    ).add_to(canvas)
    _legend(
        canvas,
        "ACS 2024 5-year households (B11001_E001). Gray means the estimate is missing. "
        "These figures are not grocery orders.",
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(destination)


def write_road_map(graph, study_area, snap_path: Path, destination: Path) -> None:
    """Draw the driving network and snapped stores. Travel time is not live traffic."""
    centroid = study_area.centroid
    canvas = folium.Map(location=[centroid.y, centroid.x], zoom_start=13, tiles="OpenStreetMap")
    edges, nodes = ox.graph_to_gdfs(graph)
    edge_geometry = edges[["geometry"]].reset_index(drop=True)
    folium.GeoJson(
        json.loads(edge_geometry.to_json()),
        name="Driving edges",
        style_function=lambda _feature: {"color": "#335577", "weight": 1.2, "opacity": 0.7},
    ).add_to(canvas)
    folium.GeoJson(
        mapping(study_area),
        name="Study area",
        style_function=lambda _feature: {"color": "#111111", "weight": 2, "fillOpacity": 0},
    ).add_to(canvas)
    try:
        import csv

        with snap_path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("snapped") not in {"True", "true"}:
                    continue
                node_id = int(row["node_id"]) if row.get("node_id") else None
                if node_id not in nodes.index:
                    continue
                point = nodes.loc[node_id].geometry
                folium.CircleMarker(
                    location=[point.y, point.x],
                    radius=5,
                    color="#0b6e4f",
                    fill=True,
                    tooltip=row.get("name") or row.get("store_id"),
                ).add_to(canvas)
    except (OSError, ValueError, KeyError):
        pass
    _legend(
        canvas,
        "Driving network from OpenStreetMap. Edge travel times are length divided by "
        "an OSM maxspeed or a configured fallback. They are not live traffic.",
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(destination)


def _legend(canvas, text: str) -> None:
    escaped = text.replace("&", "&amp;").replace("<", "&lt;")
    canvas.get_root().html.add_child(
        folium.Element(
            "<div style='position:fixed;bottom:24px;left:24px;z-index:9999;"
            "background:white;padding:8px 12px;border:1px solid #ccc;max-width:420px;"
            f"font-size:13px'>{escaped}</div>"
        )
    )
