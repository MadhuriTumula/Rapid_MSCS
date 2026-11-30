"""Preliminary Folium map of the study area and supermarket candidates."""

import json
from pathlib import Path

import folium
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry

from preprocessing.stores import StoreDecision, _store_id


def write_store_map(
    study_area: BaseGeometry,
    decisions: list[StoreDecision],
    destination: Path,
    title: str,
) -> None:
    """Write an HTML map. Store coordinates are the representative points already classified."""
    centroid = study_area.centroid
    canvas = folium.Map(
        location=[centroid.y, centroid.x],
        zoom_start=13,
        tiles="OpenStreetMap",
        control_scale=True,
    )
    folium.GeoJson(
        mapping(study_area),
        name="Study area",
        style_function=lambda _feature: {
            "color": "#1f4e79",
            "weight": 2,
            "fillColor": "#1f4e79",
            "fillOpacity": 0.08,
        },
        tooltip="Study area: union of official Buckhead-named neighborhoods",
    ).add_to(canvas)
    selected = folium.FeatureGroup(name="Selected stores", show=True)
    excluded = folium.FeatureGroup(name="Excluded candidates", show=True)
    for decision in decisions:
        if decision.latitude is None or decision.longitude is None:
            continue
        feature = decision.feature
        popup = folium.Popup(_popup_html(decision), max_width=320)
        marker = folium.CircleMarker(
            location=[decision.latitude, decision.longitude],
            radius=7 if decision.inclusion == "selected" else 5,
            color="#0b6e4f" if decision.inclusion == "selected" else "#6b7280",
            fill=True,
            fill_opacity=0.85,
            popup=popup,
            tooltip=feature.name or feature.brand or _store_id(feature),
        )
        marker.add_to(selected if decision.inclusion == "selected" else excluded)
    selected.add_to(canvas)
    excluded.add_to(canvas)
    folium.LayerControl(collapsed=False).add_to(canvas)
    legend = (
        "<div style='position:fixed;bottom:24px;left:24px;z-index:9999;"
        "background:white;padding:8px 12px;border:1px solid #ccc;font-size:13px'>"
        f"<strong>{_escape(title)}</strong><br>"
        "Boundary: City of Atlanta official neighborhoods, derived union.<br>"
        "Stores: OpenStreetMap shop=supermarket. Green is selected. Gray is excluded."
        "</div>"
    )
    canvas.get_root().html.add_child(folium.Element(legend))
    destination.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(destination)


def _popup_html(decision: StoreDecision) -> str:
    feature = decision.feature
    rows = [
        ("OSM id", f"{feature.osm_type}/{feature.osm_id}"),
        ("Name", feature.name),
        ("Brand", feature.brand),
        ("Operator", feature.operator),
        ("Address", feature.address),
        ("Status", decision.verification_status),
        ("Note", decision.review_note),
    ]
    body = "".join(
        f"<div><strong>{_escape(label)}:</strong> {_escape(value) if value else 'not provided'}</div>"
        for label, value in rows
    )
    return body


def _escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def write_store_geojson(
    decisions: list[StoreDecision],
    destination: Path,
    *,
    include_excluded: bool,
    collection_properties: dict[str, object],
) -> None:
    """Write store features. Excluded rows stay out of the cleaned file."""
    features = []
    for decision in decisions:
        if decision.inclusion != "selected" and not include_excluded:
            continue
        if decision.latitude is None or decision.longitude is None:
            continue
        feature = decision.feature
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "store_id": _store_id(feature),
                    "osm_type": feature.osm_type,
                    "osm_id": feature.osm_id,
                    "name": feature.name,
                    "brand": feature.brand,
                    "operator": feature.operator,
                    "address": feature.address,
                    "latitude": decision.latitude,
                    "longitude": decision.longitude,
                    "verification_status": decision.verification_status,
                    "inclusion": decision.inclusion,
                    "duplicate_of": decision.duplicate_of,
                    "review_note": decision.review_note,
                    "data_class": "public_source" if include_excluded else "derived",
                    "geometry_type": feature.geometry.geom_type,
                },
                "geometry": mapping(feature.geometry),
            }
        )
    document = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "EPSG:4326"}},
        "properties": collection_properties,
        "features": features,
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(document, indent=2), encoding="utf-8")
