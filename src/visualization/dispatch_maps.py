"""Map of dispatched road routes for one demand scenario."""

from pathlib import Path

import folium
import geopandas as gpd
import pandas as pd
from shapely.geometry.base import BaseGeometry

from optimization.node_times import NodeTimes

STRATEGY_COLORS = {
    "store_anchored": "#1f618d",
    "zone_based": "#b9770e",
    "dynamic_repositioning": "#7d3c98",
}


def write_dispatch_map(
    legs: pd.DataFrame,
    stores: list[dict],
    zones: gpd.GeoDataFrame,
    study: BaseGeometry,
    times: NodeTimes,
    destination: Path,
    *,
    scenario: str,
) -> None:
    """One toggleable layer of road routes per run. Reposition legs are dashed."""
    centroid = study.centroid
    canvas = folium.Map(location=[centroid.y, centroid.x], zoom_start=14, tiles="OpenStreetMap")
    folium.GeoJson(
        zones.__geo_interface__,
        name="Delivery zones",
        style_function=lambda _feature: {"color": "#555555", "weight": 2, "fillOpacity": 0.04},
        tooltip=folium.GeoJsonTooltip(fields=["zone_id", "household_count"], aliases=["Zone", "Households"]),
    ).add_to(canvas)
    for run_id, run_legs in legs.groupby("run_id", sort=True):
        strategy = next((key for key in STRATEGY_COLORS if f"-{key}-" in f"-{run_id}-"), "")
        color = STRATEGY_COLORS.get(strategy, "#333333")
        layer = folium.FeatureGroup(name=f"Routes: {run_id}", show=strategy == "zone_based")
        for leg in run_legs.itertuples(index=False):
            nodes = [node for node in str(leg.path_node_ids).split(";") if node]
            points = [times.latlon(_node(times, node)) for node in nodes]
            if len(points) < 2:
                continue
            folium.PolyLine(
                points,
                color=color,
                weight=2,
                opacity=0.55,
                dash_array="6 6" if leg.leg_type == "reposition" else None,
                tooltip=f"{leg.trip_id} {leg.leg_type} {leg.travel_minutes} min",
            ).add_to(layer)
        layer.add_to(canvas)
    for store in stores:
        folium.CircleMarker(
            location=[float(store["latitude"]), float(store["longitude"])],
            radius=7,
            color="#7b241c",
            fill=True,
            fill_opacity=0.9,
            tooltip=f"{store['name']} ({store['store_id']})",
        ).add_to(canvas)
    folium.LayerControl(collapsed=False).add_to(canvas)
    _legend(
        canvas,
        f"Synthetic {scenario} demand. Each line follows the road nodes of a dispatched leg "
        "on the OSM driving network. Blue is store-anchored, amber is zone-based, purple is "
        "dynamic repositioning. Dashed lines are repositioning moves. Travel times are "
        "estimates, and the routes are a deterministic dispatch replay, not observed trips.",
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(destination)


def _node(times: NodeTimes, text: str):
    if text in times.index:
        return text
    try:
        number = int(text)
    except ValueError:
        return text
    return number if number in times.index else text


def _legend(canvas, text: str) -> None:
    escaped = text.replace("&", "&amp;").replace("<", "&lt;")
    canvas.get_root().html.add_child(
        folium.Element(
            "<div style='position:fixed;bottom:24px;left:24px;z-index:9999;"
            "background:white;padding:8px 12px;border:1px solid #ccc;max-width:460px;"
            f"font-size:13px'>{escaped}</div>"
        )
    )
